'use strict';

let finderState = null;
const resetFinder = () => { finderState = null; };

const finderSteps = [
  {key:'events',title:'Which events do you compete in?',short:'Events',info:'Checks each program’s posted event cutoffs.'},
  {key:'marks',title:'How close should your marks be?',short:'Marks',info:'Compares your best marks with posted cutoffs. Lower is better for times, higher for jumps, throws, and points.'},
  {key:'divisions',title:'Which divisions interest you?',short:'Division',info:'Uses each program’s verified division.'},
  {key:'regions',title:'Where would you like to compete?',short:'Location',info:'Uses each program’s verified region.'},
  {key:'academics',title:'What are your academics?',short:'Academics',info:'Turns your GPA and best test score into the academic index coaches use, then checks posted minimums.'}
];

function finderAnswers(finder) {
  const answers = {reach:0};
  const live = finder.step >= finderSteps.length ? finderSteps : finderSteps.slice(0,finder.step + 1);
  for (const {key} of live) {
    if (finder.skipped.has(key)) continue;
    if (key === 'marks') {
      answers.marks = Object.fromEntries(finder.events.filter(event => finder.marks[event]).map(event => [event,finder.marks[event]]));
      answers.reach = finder.reach;
    } else if (key === 'academics') Object.assign(answers,finder.academics);
    else answers[key] = [...finder[key]];
  }
  return answers;
}

const initials = name => name.split(/\s+/).filter(word => /^[A-Z0-9]/i.test(word) && !/^(of|the|and|at)$/i.test(word)).map(word => word[0]).slice(0,2).join('').toUpperCase();
// A track-oval monogram stands in for a school logo, which TrackSpot doesn't store.
const monogram = name => svg('svg',{class:'monogram',viewBox:'0 0 120 84','aria-hidden':'true'},
  svg('rect',{class:'lane-outer',x:3,y:3,width:114,height:78,rx:39}),svg('rect',{class:'lane-inner',x:12,y:12,width:96,height:60,rx:30}),
  svg('text',{x:60,y:52,'text-anchor':'middle'},initials(name)));

function finderPage(account) {
  const defaults = () => {
    const best = Object.fromEntries(topMarks(profileMarks(account.data)).marks.map(({event,value}) => [event,value]));
    const {gpa,sat,act} = account.data;
    return {step:-1,skipped:new Set(),events:Object.keys(best),marks:best,reach:0,divisions:new Set(),regions:new Set(),
      academics:{gpa:gpa ?? '',sat:sat ?? '',act:act ?? ''},results:null};
  };
  finderState ??= defaults();
  const finder = finderState;
  const root = div('finder');
  const programs = account.programs;
  let request = 0, timer;

  if (!programs.length) return [heading('Find your program'),emptyState('No programs yet','Programs appear here once their coaches are verified.')];

  function startScreen() {
    const shapes = ['bar','oval','hurdle','disc','oval','hurdle','bar','disc'];
    const tiles = [...programs.slice(0,8).map(program => monogram(program.name)),
      ...shapes.map(shape => svg('svg',{class:'finder-shape',viewBox:'0 0 100 100'},...{
        oval:[svg('rect',{class:'solid',x:6,y:24,width:88,height:52,rx:26}),svg('rect',{class:'cut',x:18,y:36,width:64,height:28,rx:14})],
        hurdle:[svg('path',{d:'M14 24h72v14H14zM22 38v44M78 38v44M12 82h20M68 82h20'})],
        bar:[svg('path',{d:'M16 12v76M84 12v76M16 34h68M8 88h16M76 88h16'})],
        disc:[svg('circle',{class:'solid',cx:50,cy:50,r:40}),svg('circle',{class:'cut',cx:50,cy:50,r:24}),svg('circle',{class:'cut',cx:50,cy:50,r:7})]
      }[shape]))].slice(0,10);
    const edge = div('finder-edge',tiles.map((tile,index) => div('edge-item edge-' + index,tile)));
    edge.setAttribute('aria-hidden','true');
    root.className = 'finder is-start';
    root.replaceChildren(edge,div('finder-intro',el('h1',{},'Find your program'),
      el('p',{},`Answer five quick questions to narrow ${plural(programs.length,'program')} on TrackSpot. Skip any you like.`),
      button('Start',() => go(0),{class:'primary'})));
  }

  function go(step) {
    finder.step = step;
    if (step < 0) startScreen();
    else drawQuestion();
    if (step >= 0) {
      refreshResults();
      root.querySelector('.finder-title')?.focus({preventScroll:true});
      window.scrollTo(0,0);
    }
  }

  const grid = el('ul',{class:'school-grid'});
  const status = el('p',{class:'finder-count',role:'status'});
  const problem = div('');

  async function refreshResults() {
    const current = ++request;
    try {
      const {results} = await post('find-programs',finderAnswers(finder));
      if (current !== request) return;
      finder.results = new Map(results.map(result => [result.id,result]));
      problem.replaceChildren();
    } catch (error) {
      if (current !== request) return;
      problem.replaceChildren(el('p',{class:'finder-error',role:'alert'},error.message));
    }
    drawGrid();
  }
  const answerChanged = () => {
    finder.skipped.delete(finderSteps[finder.step].key);
    clearTimeout(timer);
    timer = setTimeout(refreshResults,180);
  };

  const reasonList = reasons => el('ul',{class:'reason-list'},reasons.map(({matches,text}) =>
    el('li',{class:matches ? 'is-match' : matches === false ? 'is-miss' : ''},
      el('span',{'aria-hidden':'true'},matches ? '✓' : matches === false ? '✕' : '–'),
      el('span',{},el('span',{class:'visually-hidden'},matches ? 'Match: ' : matches === false ? 'No match: ' : 'Unknown: '),text))));
  const resultFor = program => finder.results?.get(program.id) ?? {match:true,reasons:[]};

  let opened = new Set();
  function tile(program, done) {
    const {match,reasons} = resultFor(program);
    const why = !match ? 'Why it’s ruled out' : reasons.some(({matches}) => matches) ? 'Why it matches' : 'Not ruled out';
    return el('li',{class:'school' + (match ? '' : ' is-out'),'data-id':program.id},monogram(program.name),
      el(done ? 'h3' : 'h2',{},link(program.name,'#program/' + program.id)),
      el('p',{class:'muted school-place'},[program.level,done ? program.location || program.region : program.region].filter(Boolean).map(text => el('span',{},text))),
      reasons.length && (done || !match || reasons.some(({matches}) => matches)) ? el('details',{open:done || opened.has(String(program.id))},el('summary',{},why,el('span',{class:'visually-hidden'},' ' + program.name)),reasonList(reasons)) : null);
  }

  function drawGrid() {
    const done = finder.step >= finderSteps.length;
    const matches = programs.filter(program => resultFor(program).match), out = programs.filter(program => !resultFor(program).match);
    status.replaceChildren(`${matches.length} of ${programs.length} `,el('span',{class:'count-noun'},(programs.length === 1 ? 'program' : 'programs') + ' '),'match');
    // Keep open explanations open while the grid updates.
    opened = new Set([...root.querySelectorAll('.school details[open]')].map(item => item.closest('.school').dataset.id));
    grid.replaceChildren(...matches.map(program => tile(program,done)));
    const empty = matches.length ? null : emptyState('No programs match every answer','Go back and widen an answer, or skip a question.');
    extra.replaceChildren(...[empty,out.length ? el('details',{class:'ruled-out',open:done && !matches.length},
      el('summary',{},`Ruled out (${out.length})`),el('ul',{class:'school-grid'},out.map(program => tile(program,true)))) : null].filter(Boolean));
  }
  const extra = div('');

  const chip = (text, on, toggle) => {
    const control = button(text,() => {
      toggle();
      control.setAttribute('aria-pressed',String(control.getAttribute('aria-pressed') !== 'true'));
      answerChanged();
    },{class:'chip','aria-pressed':String(on)});
    return control;
  };
  const toggleIn = (set, value) => () => { if (!set.delete(value)) set.add(value); };

  const controls = {
    events() {
      const chips = div('chips');
      const add = el('select',{'aria-label':'Add an event'});
      const draw = () => {
        chips.replaceChildren(...finder.events.map(event => button([event,el('span',{'aria-hidden':'true'},' ✕')],() => {
          finder.events = finder.events.filter(item => item !== event);
          draw();
          add.focus();
          answerChanged();
        },{class:'chip','aria-label':'Remove ' + event})));
        add.replaceChildren(el('option',{value:''},'Add an event'),...Object.entries(state.disciplines).map(([label,events]) =>
          el('optgroup',{label},events.filter(event => !finder.events.includes(event)).map(event => el('option',{value:event},event)))));
      };
      add.addEventListener('change',() => {
        if (!add.value) return;
        finder.events = [...finder.events,add.value];
        draw();
        answerChanged();
      });
      draw();
      return [chips,el('span',{class:'select-control'},add)];
    },
    marks() {
      if (!finder.events.length) return [el('p',{class:'muted'},'Go back and add an event to compare marks.')];
      const output = el('output',{});
      const slider = input('reach',finder.reach,{type:'range',min:0,max:10,step:1,'aria-label':'How far from a cutoff your marks can be'});
      const describe = () => {
        output.textContent = finder.reach ? `Within ${finder.reach}% of a cutoff` : 'Must meet a cutoff';
        slider.setAttribute('aria-valuetext',output.textContent);
        slider.style.setProperty('--fill',finder.reach * 10 + '%');
      };
      slider.addEventListener('input',() => { finder.reach = Number(slider.value); describe(); answerChanged(); });
      describe();
      return [slider,div('slider-ends',el('span',{},'Meets cutoff'),output,el('span',{},'Within 10%')),
        div('fields mark-fields',finder.events.map(event => {
          const value = finder.marks[event];
          const control = input('mark-' + event,value == null ? '' : typeof value === 'number' && state.events[event] === 'seconds'
            ? displayMark(event,value).replace(' s','') : value,{autocomplete:'off',placeholder:state.events[event] === 'seconds' ? 'mm:ss or seconds' : state.events[event]});
          control.addEventListener('input',() => { finder.marks[event] = control.value.trim(); answerChanged(); });
          return field(event,control);
        }))];
    },
    divisions:() => [div('chips',[...new Set(programs.map(program => program.level))].sort().map(level =>
      chip(level,finder.divisions.has(level),toggleIn(finder.divisions,level))))],
    regions() {
      const regions = [...new Set(programs.map(program => program.region).filter(Boolean))].sort();
      return [regions.length ? div('chips',regions.map(region => chip(region,finder.regions.has(region),toggleIn(finder.regions,region))))
        : el('p',{class:'muted'},'No programs list a region yet. Skip this question.')];
    },
    academics:() => [div('fields academic-fields',[['gpa','Unweighted GPA',{min:0,max:4,step:.01}],['sat','SAT (optional)',{min:400,max:1600}],['act','ACT (optional)',{min:1,max:36}]]
      .map(([key,label,limits]) => {
        const control = input(key,key === 'gpa' ? formatGpa(finder.academics.gpa) : finder.academics[key],{type:'number',inputmode:'decimal',...limits});
        control.addEventListener('input',() => { if (control.validity.valid) { finder.academics[key] = control.value; answerChanged(); } });
        return field(label,control);
      }))]
  };

  function drawQuestion() {
    const done = finder.step >= finderSteps.length;
    root.className = 'finder' + (done ? ' is-done' : '');
    if (done) {
      root.replaceChildren(el('header',{class:'finder-results'},el('h1',{class:'finder-title',tabindex:-1},'Your matches'),status,
        div('actions',button('Back to questions',() => go(finderSteps.length - 1)),button('Start over',() => {
          finderState = Object.assign(finder,defaults());
          go(-1);
        }))),problem,grid,extra);
      return;
    }
    const step = finderSteps[finder.step];
    const info = el('p',{class:'finder-info',id:'finder-info',hidden:true},step.info);
    const infoToggle = button('i',() => {
      info.hidden = !info.hidden;
      infoToggle.setAttribute('aria-expanded',String(!info.hidden));
    },{class:'info-button','aria-label':'About this question','aria-expanded':'false','aria-controls':'finder-info'});
    const panel = el('section',{class:'finder-panel','aria-labelledby':'finder-question'},
      div('finder-head',button('‹',() => go(finder.step - 1),{class:'step-button','aria-label':'Previous question'}),
        div('finder-question',el('small',{},`${step.short} · ${finder.step + 1} of ${finderSteps.length}`),
          div('finder-line',el('h1',{class:'finder-title',id:'finder-question',tabindex:-1},step.title),infoToggle)),
        button('›',() => go(finder.step + 1),{class:'step-button','aria-label':'Next question'})),
      info,div('finder-control',controls[step.key]()),problem,
      div('finder-foot',button('Skip',() => {
        finder.skipped.add(step.key);
        go(finder.step + 1);
      },{class:'text-button'}),status,button(finder.step === finderSteps.length - 1 ? 'See matches' : 'Next',() => go(finder.step + 1),{class:'primary'})));
    root.replaceChildren(grid,extra,panel);
  }

  if (finder.step < 0) startScreen();
  else { drawQuestion(); refreshResults(); }
  return root;
}
