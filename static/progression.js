'use strict';

const dayFormat = new Intl.DateTimeFormat(undefined,{dateStyle:'medium'});
const shortDayFormat = new Intl.DateTimeFormat(undefined,{month:'short',day:'numeric'});
// Dates arrive as YYYY-MM-DD. Build them in local time so the day never shifts.
const localDay = value => new Date(...value.split('-').map((part,index) => part - (index === 1 ? 1 : 0)));
const formatDay = value => dayFormat.format(localDay(value));
const dayTag = value => el('time',{datetime:value},formatDay(value));
function today() {
  const now = new Date();
  return [now.getFullYear(),now.getMonth() + 1,now.getDate()].map(part => String(part).padStart(2,'0')).join('-');
}

async function getHistory(path) {
  const response = await request('/api/' + path);
  const payload = await response.json();
  if (!response.ok) throw new Error(payload.error);
  return payload;
}

function changeWord(event, change) {
  const unit = state.events[event];
  if (unit === 'seconds') return change > 0 ? 'faster' : 'slower';
  if (unit === 'points' || ['High Jump','Pole Vault'].includes(event)) return change > 0 ? 'higher' : 'lower';
  return change > 0 ? 'farther' : 'shorter';
}

function changeText(event, point) {
  if (!point.change) return point.change === 0 ? 'Same as the previous result' : 'First dated result';
  const suffix = {seconds:'s',meters:' m',points:' pts'}[state.events[event]];
  return `${point.change > 0 ? '▲' : '▼'} ${Number(Math.abs(point.change).toFixed(2))}${suffix} ${changeWord(event,point.change)}`;
}

function axisTicks(low, high) {
  const rough = (high - low) / 4;
  const power = 10 ** Math.floor(Math.log10(rough));
  const step = [1,2,2.5,5,10].map(factor => factor * power).find(value => value >= rough);
  const ticks = [];
  for (let value = Math.ceil(low / step) * step; value <= high + step / 1000; value += step) ticks.push(Number(value.toFixed(4)));
  return ticks;
}

// Better marks are always drawn higher, so the time axis runs from slow to fast.
function progressionChart(series) {
  const {event,points,lower_is_better:lowerIsBetter} = series;
  const best = points.reduce((top,point,index) =>
    (lowerIsBetter ? point.mark < points[top].mark : point.mark > points[top].mark) ? index : top,0);
  const holder = div('chart-plot');
  const callout = div('chart-callout');
  callout.setAttribute('aria-hidden','true');
  let selected = best, nodes = [], place = () => {};

  function select(index, focus) {
    selected = index;
    const point = points[index];
    nodes.forEach((node,position) => {
      node.classList.toggle('is-selected',position === index);
      node.setAttribute('tabindex',position === index ? '0' : '-1');
      node.setAttribute('aria-pressed',String(position === index));
    });
    callout.className = 'chart-callout' + (point.change > 0 ? ' is-up' : '');
    callout.replaceChildren(el('strong',{},displayMark(event,point.mark)),
      el('span',{class:'muted'},[formatDay(point.date),point.meet].filter(Boolean).join(' · ')),
      el('span',{class:'callout-change'},changeText(event,point)),
      ...[index === best ? 'Best dated mark' : point.pr ? 'PR at the time' : null,
        point.notable ? `Notable: ${Math.abs(point.percent).toFixed(1)}% change` : null].filter(Boolean).map(text => el('span',{},text)));
    place();
    if (focus) nodes[index].focus();
  }

  function draw() {
    // Medium charts get headroom so the callout can sit beside a high point. On phones it sits below the chart.
    const width = holder.clientWidth, headroom = width >= 480 && width < 700 ? 70 : 0, height = (width < 480 ? 280 : 340) + headroom;
    if (!width) return;
    const edge = {left:62,right:22,top:34 + headroom,bottom:46};
    const marks = points.map(point => point.mark);
    const low = Math.min(...marks), high = Math.max(...marks);
    const pad = (high - low || high * .02) * .22;
    const bounds = [low - pad,high + pad];
    const plotHeight = height - edge.top - edge.bottom;
    const inset = Math.min(28,width * .05);
    const x = index => edge.left + inset + (points.length === 1 ? .5 : index / (points.length - 1)) * (width - edge.left - edge.right - 2 * inset);
    const y = mark => {
      const share = (mark - bounds[0]) / (bounds[1] - bounds[0]);
      return edge.top + (lowerIsBetter ? share : 1 - share) * plotHeight;
    };
    const base = height - edge.bottom;
    const chart = svg('svg',{class:'chart',viewBox:`0 0 ${width} ${height}`,width,height,role:'group',
      'aria-label':`${trackSeasons[series.season]} ${event} results. Better marks are higher. Use the arrow keys to move between results.`});
    chart.append(svg('defs',{},svg('linearGradient',{id:'chart-fill',x1:0,y1:0,x2:0,y2:1},
      svg('stop',{class:'fill-top',offset:'0'}),svg('stop',{class:'fill-end',offset:'1'}))));
    for (const tick of axisTicks(...bounds)) {
      chart.append(svg('line',{class:'chart-grid',x1:edge.left,x2:width - edge.right,y1:y(tick),y2:y(tick)}),
        svg('text',{class:'chart-text',x:edge.left - 10,y:y(tick) + 4,'text-anchor':'end'},displayMark(event,tick)));
    }
    // Results are evenly spaced in date order. Dividers separate years.
    const gap = points.length > 1 ? x(1) - x(0) : width;
    const every = Math.max(1,Math.ceil(52 / gap));
    let yearStart = 0;
    points.forEach((point,index) => {
      if (index % every === 0) chart.append(svg('text',{class:'chart-text',x:x(index),y:base + 18,'text-anchor':'middle'},shortDayFormat.format(localDay(point.date))));
      const last = index === points.length - 1 || points[index + 1].year !== point.year;
      if (!last) return;
      chart.append(svg('text',{class:'chart-text chart-year',x:(x(yearStart) + x(index)) / 2,y:base + 36,'text-anchor':'middle'},String(point.year)));
      if (index < points.length - 1) {
        const divider = (x(index) + x(index + 1)) / 2;
        chart.append(svg('line',{class:'chart-divider',x1:divider,x2:divider,y1:edge.top,y2:base + 38}));
      }
      yearStart = index + 1;
    });
    const path = points.map((point,index) => `${index ? 'L' : 'M'}${x(index)} ${y(point.mark)}`).join('');
    if (points.length > 1) chart.append(svg('path',{class:'chart-area',d:`${path}L${x(points.length - 1)} ${base}L${x(0)} ${base}Z`,fill:'url(#chart-fill)'}));
    chart.append(svg('path',{class:'chart-line',d:path}));
    nodes = points.map((point,index) => {
      const flags = [index === best ? 'best dated mark' : point.pr ? 'PR at the time' : null,point.notable ? 'notable change' : null];
      const node = svg('g',{class:'chart-point' + (point.pr || index === best ? ' is-pr' : ''),role:'button',
        'aria-label':[displayMark(event,point.mark),formatDay(point.date),point.meet,changeText(event,point).replace(/[▲▼] /,''),...flags].filter(Boolean).join(', ')},
        svg('circle',{class:'chart-hit',cx:x(index),cy:y(point.mark),r:Math.max(12,Math.min(22,gap / 2))}),
        svg('circle',{class:'chart-halo',cx:x(index),cy:y(point.mark),r:12}),
        svg('circle',{class:'chart-dot',cx:x(index),cy:y(point.mark),r:point.pr || index === best ? 6 : 4.5}));
      const label = index === best || point.pr ? 'PR' : point.notable ? (point.change > 0 ? '▲' : '▼') : null;
      if (label) node.append(svg('text',{class:'chart-flag' + (point.change > 0 ? ' is-up' : ''),x:x(index),y:y(point.mark) - 13,'text-anchor':'middle'},label));
      node.addEventListener('click',() => select(index,true));
      node.addEventListener('pointerenter',event => { if (event.pointerType === 'mouse') select(index); });
      node.addEventListener('keydown',event => {
        const target = {ArrowRight:index + 1,ArrowLeft:index - 1,Home:0,End:points.length - 1}[event.key];
        if (event.key === 'Enter' || event.key === ' ') event.preventDefault();
        if (target == null) return;
        event.preventDefault();
        select(Math.max(0,Math.min(points.length - 1,target)),true);
      });
      return node;
    });
    const leader = svg('line',{class:'chart-leader'});
    chart.append(leader,...nodes);
    place = () => {
      const pointX = x(selected), pointY = y(points[selected].mark);
      const box = callout.getBoundingClientRect();
      // Try each side of the point and keep the spot that hides the fewest points, then the least of the line, then sits closest.
      const covered = ({left,top}) => {
        let hidden = points.filter(({mark},index) => x(index) > left - 10 && x(index) < left + box.width + 10
          && y(mark) > top - 10 && y(mark) < top + box.height + 30).length * 100;
        for (let step = 0; step <= (points.length - 1) * 12; step += 1) {
          const from = Math.min(points.length - 1,Math.floor(step / 12)), to = Math.min(points.length - 1,from + 1), share = step % 12 / 12;
          const lineX = x(from) + (x(to) - x(from)) * share;
          const lineY = y(points[from].mark) + (y(points[to].mark) - y(points[from].mark)) * share;
          if (lineX > left - 6 && lineX < left + box.width + 6 && lineY > top - 6 && lineY < top + box.height + 6) hidden += 1;
        }
        const awayX = Math.max(left - pointX,0,pointX - left - box.width), awayY = Math.max(top - pointY,0,pointY - top - box.height);
        return hidden + Math.hypot(awayX,awayY) / 12;
      };
      const spots = [];
      for (const left of [pointX + 18,pointX - 18 - box.width,pointX - 60 - box.width,pointX + 60,pointX - box.width / 2,pointX - box.width + 24,pointX - 24]) {
        for (const top of [pointY - box.height / 2,pointY - box.height - 20,0,...[20,40,60,80,100].map(drop => pointY + drop),base - box.height]) {
          spots.push({left:Math.max(0,Math.min(width - box.width,left)),top:Math.max(0,Math.min(base - box.height,top))});
        }
      }
      const spot = spots.reduce((bestSpot,next) => covered(next) < covered(bestSpot) ? next : bestSpot);
      callout.style.left = spot.left + 'px';
      callout.style.top = spot.top + 'px';
      const ends = {x1:pointX,y1:pointY,x2:Math.max(spot.left,Math.min(spot.left + box.width,pointX)),y2:Math.max(spot.top,Math.min(spot.top + box.height,pointY))};
      Object.entries(ends).forEach(([key,value]) => leader.setAttribute(key,value));
    };
    const focused = nodes.length && holder.contains(document.activeElement);
    holder.replaceChildren(chart,callout);
    select(selected,focused);
  }
  let drawn = 0;
  new ResizeObserver(() => {
    if (holder.clientWidth !== drawn) { drawn = holder.clientWidth; draw(); }
  }).observe(holder);
  return holder;
}

function progressionTable({event,points}) {
  return el('details',{class:'chart-table'},el('summary',{},'View as a table'),
    div('table-scroll',el('table',{},el('thead',{},el('tr',{},['Date','Mark','Change','Meet'].map(text => el('th',{scope:'col'},text)))),
      el('tbody',{},[...points].reverse().map(point => el('tr',{},el('td',{},dayTag(point.date)),
        el('td',{},displayMark(event,point.mark),point.pr ? ' (PR)' : ''),el('td',{},changeText(event,point)),el('td',{},point.meet || '—')))))));
}

function progressionSummary({summary}) {
  // Highlight the amount in the calculated sentence.
  const [,before,amount,after] = summary.headline.match(/^((?:Dropped|Added) )([\d.]+(?:s| m| points))(.*)$/) ?? [null,summary.headline,null,''];
  const marks = {up:'▲',down:'▼',pr:'★',info:'•'};
  return el('aside',{class:'progress-panel','aria-label':'Progression summary'},
    el('p',{class:'progress-headline','aria-live':'polite'},before,amount ? el('span',{class:'progress-amount'},amount) : null,after),
    el('ul',{},summary.details.map(({kind,text}) => el('li',{class:'is-' + kind},el('span',{'aria-hidden':'true'},marks[kind]),text))),
    el('p',{class:'progress-note muted'},'Calculated from the athlete’s dated results. PRs and changes of 2% or more are marked.'));
}

function progressionSection(athlete) {
  const body = div('');
  const section = el('section',{class:'progression','aria-labelledby':'progression-title'},el('h2',{id:'progression-title'},'Progression'),body);
  function show(series) {
    if (!series.length) {
      body.replaceChildren(emptyState('No dated results yet','The chart appears once this athlete adds results with dates. Their listed PRs are under More Info.'));
      return;
    }
    const chartArea = div('progress-main'), panel = div('');
    const choose = item => {
      tabs.forEach((tab,index) => tab.setAttribute('aria-pressed',String(series[index] === item)));
      const unit = state.events[item.event];
      const better = changeWord(item.event,1);
      chartArea.replaceChildren(
        div('chart-head',el('h3',{},`${item.event}, ${item.season}`),
          el('span',{class:'chart-direction'},`↑ ${better[0].toUpperCase() + better.slice(1)}`,
            el('small',{},unit === 'seconds' ? 'Lower times are better' : 'Higher marks are better'))),
        progressionChart(item),progressionTable(item));
      panel.replaceChildren(progressionSummary(item));
    };
    const tabs = series.map(item => button(`${item.event} · ${trackSeasons[item.season]}`,() => choose(item),{'aria-pressed':'false'}));
    choose(series[0]);
    body.replaceChildren(div('chart-tabs',tabs),div('progress-layout',panel,chartArea));
    body.firstChild.setAttribute('role','group');
    body.firstChild.setAttribute('aria-label','Event');
  }
  async function start() {
    body.replaceChildren(loadingState('Loading results…'));
    try {
      show((await getHistory('progression/' + athlete)).series);
    } catch (error) {
      body.replaceChildren(errorState('Results couldn’t load',error.message,start));
    }
  }
  start();
  return section;
}

function resultsPage(account) {
  const results = [...account.results].reverse();
  let editing = null;
  const event = select('event',Object.keys(state.events),results[0]?.event ?? profileMarks(account.data)[0]?.event);
  const season = el('select',{name:'season',required:true},Object.entries(trackSeasons).map(([value,label]) => el('option',{value},label)));
  if (results[0]) season.value = results[0].season;
  const date = input('date','',{type:'date',required:true,min:'1990-01-01',max:today()});
  const mark = input('mark','',{required:true,autocomplete:'off'});
  const meet = input('meet','',{maxlength:120});
  const unit = el('span',{});
  const updateUnit = () => {
    unit.textContent = 'Mark (' + (state.events[event.value] === 'seconds' ? 'seconds or mm:ss' : state.events[event.value]) + ')';
  };
  event.addEventListener('change',updateUnit);
  updateUnit();
  const title = el('h2',{},'Add a result');
  const save = submit('Add result');
  const cancel = button('Cancel edit',() => edit(null));
  cancel.hidden = true;
  function edit(result) {
    editing = result?.id ?? null;
    title.textContent = result ? 'Edit result' : 'Add a result';
    save.textContent = result ? 'Save result' : 'Add result';
    cancel.hidden = !result;
    if (result) {
      event.value = result.event;
      season.value = result.season;
      updateUnit();
    }
    date.value = result?.date ?? '';
    mark.value = !result ? '' : state.events[result.event] === 'seconds' ? displayMark(result.event,result.mark).replace(' s','') : result.mark;
    meet.value = result?.meet ?? '';
    event.focus();
  }
  const row = result => el('li',{class:'result-row'},
    div('result-main',el('strong',{},displayMark(result.event,result.mark)),badge(`${result.event} · ${trackSeasons[result.season]}`,eventDiscipline(result.event))),
    div('result-where',dayTag(result.date),result.meet ? el('span',{},result.meet) : null),
    div('actions',result.beats_pr ? button('Update PR',() => send('use-result-as-pr',{id:result.id},'PR updated.'),{class:'primary',
      'aria-label':`Update ${result.event} PR to ${displayMark(result.event,result.mark)}`}) : null,
      button('Edit',() => edit(result),{'aria-label':`Edit ${result.event} result from ${formatDay(result.date)}`}),
      button('Delete',() => {
        if (window.confirm(`Delete this ${result.event} result?`)) send('delete-result',{id:result.id},'Result deleted.');
      },{'aria-label':`Delete ${result.event} result from ${formatDay(result.date)}`})));
  return [heading('Results','Add dated marks to show your progression. Coaches who can see your event marks can see these too.'),
    div('card',title,form(data => send('save-result',{...data,id:editing},editing ? 'Result saved.' : 'Result added.'),
      div('fields',field('Event',event),field('Season',season),field('Date',date),field(unit,mark),field('Meet (optional)',meet)),
      div('actions',save,cancel))),
    results.length ? el('section',{class:'section'},el('h2',{},plural(results.length,'result')),el('ul',{class:'result-list'},results.map(row)))
      : emptyState('No results yet','Add at least two results in one event to show a trend.')];
}
