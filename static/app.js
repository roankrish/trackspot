'use strict';

const app = document.querySelector('#app');
const notice = document.querySelector('#notice');
const navigation = document.querySelector('#navigation');
const brand = document.querySelector('.brand');
const themeToggle = document.querySelector('#theme-toggle');
const currentYear = new Date().getFullYear();
const labels = {academic:'Academic index', overall:'Program recruit score',
  athletic:'Athletic fit', marks:'Event marks', gpa:'GPA', sat:'SAT', act:'ACT', contact:'Contact information',
  background:'Athlete background'};
const statusOptions = ['Submitted', 'Interested', 'Closed', 'Offered'];
let state, mode = 'athlete', standardsCategory;

function el(tag, attrs = {}, ...children) {
  const element = document.createElement(tag);
  for (const [key, value] of Object.entries(attrs)) {
    if (key.startsWith('on')) element.addEventListener(key.slice(2), value);
    else if (value === true) element.setAttribute(key, '');
    else if (value !== false && value != null) element.setAttribute(key, value);
  }
  element.append(...children.flat().filter(child => child != null));
  return element;
}
const div = (cls, ...children) => el('div', {class:cls}, ...children);
const button = (text, click, attrs = {}) => el('button', {type:'button', onclick:click, ...attrs}, text);
const heading = (text, detail) => div('page-heading', el('h1',{},text),
  detail ? el('p',{class:'muted'},detail) : null);
const link = (text, href, attrs = {}) => el('a',{href,...attrs},text);
const field = (label, control) => el('label',{},label,
  control.tagName === 'SELECT' ? el('span',{class:'select-control'},control) : control);
const input = (name, value = '', attrs = {}) => el('input',{name,value,...attrs});
function select(name, options, value) {
  const control = el('select',{name}, options.map(choice => el('option',{value:choice}, choice)));
  if (value != null) control.value = value;
  return control;
}
function say(message, error = false) {
  notice.className = 'wrap notice' + (error ? ' error' : '');
  notice.textContent = message;
}
async function load() {
  const response = await fetch('/api/state');
  if (!response.ok) throw new Error('Could not load the tracker.');
  state = await response.json();
  if (state.account?.role !== 'coach') standardsCategory = undefined;
  render();
}
async function send(action, data, success) {
  say('');
  try {
    const response = await fetch('/api/' + action, {
      method:'POST', headers:{'Content-Type':'application/json'}, body:JSON.stringify(data)
    });
    const payload = await response.json();
    if (!response.ok) throw new Error(payload.error);
    if (action === 'logout') history.replaceState(null, '', location.pathname + location.search);
    await load();
    say(success);
  } catch (error) {
    say(error.message, true);
  }
}
function form(save, ...children) {
  return el('form', {onsubmit:async event => {
    event.preventDefault();
    const target = event.currentTarget;
    const submit = target.querySelector('[type=submit]');
    submit.disabled = true;
    try {
      await save(Object.fromEntries(new FormData(target)), target);
    } catch (error) {
      say(error.message, true);
    } finally {
      submit.disabled = false;
    }
  }}, children);
}
const submit = text => el('button',{type:'submit',class:'primary'},text);

function landing() {
  return [
    el('section',{class:'landing'},
      el('h1',{},'Changing the World of Track'),
      el('p',{},'A recruiting hub for track and field athletes and college coaches.'),
      el('img',{class:'landing-photo',src:'/track-hero.jpg',alt:'Blue running lanes curving toward distant mountains',width:1536,height:1024})),
    el('section',{id:'about',class:'about card'},el('h2',{},'About TrackSpot'),
      el('p',{},'Athletes can track their personal bests, explore college programs, and share a recruiting profile. Coaches can set recruiting standards, review submissions, and organize their team by season.'),
      link('Sign up / Sign in','#signin',{class:'primary'}))
  ];
}

function auth() {
  const register = location.hash === '#signup';
  const title = register ? 'Create athlete account' : 'Sign in';
  const email = input('email','',{type:'email',required:true,autocomplete:'username'});
  const password = input('password','',{type:'password',required:true,maxlength:128,
    minlength:12,autocomplete:register ? 'new-password' : 'current-password'});
  const login = data => send(register ? 'register' : 'login',
    {...data,role:register ? 'athlete' : mode}, 'Signed in.');
  const roles = [['coach','For coaches'],['athlete','For athletes']].map(([key,label]) =>
    button(label, () => {
      mode = key;
      roles.forEach(control =>
        control.setAttribute('aria-pressed', String(control.dataset.role === mode)));
    }, {'data-role':key, 'aria-pressed':String(mode === key)}));
  return div('auth', heading(title), !register ? el('div',{
    class:'role-switch', role:'group', 'aria-label':'Sign-in role'
  }, roles) : null,
    div('card', form(login,
      register ? field('Display name', input('name','',{required:true,maxlength:80})) : null,
      register ? field('Competition category',select('category',state.categories)) : null,
      field('Email',email), field('Password',password), submit(register ? title : 'Sign in')),
    el('p',{class:'auth-footer'},register ? link('Already registered? Sign in','#signin')
      : link('New athlete? Sign up','#signup')),
    state.demo && !register ? button('Use demo credentials', () => {
      email.value = mode === 'coach' ? 'coach@example.test' : 'runner@example.test';
      password.value = 'track-demo-2026';
    },{class:'demo-button'}) : null));
}
function formatDecimal(value, places) {
  if (value == null || value === '') return '';
  const [whole, fraction = ''] = String(value).split('.');
  return whole + '.' + fraction.padEnd(places,'0');
}

function formatGpa(value) {
  return formatDecimal(value, Number.isInteger(value) ? 1 : 2);
}

function eventEditor(title, entries) {
  const rows = div('event-rows');
  function add(event, value) {
    const choice = select('event',Object.keys(state.events),event);
    const unit = el('span',{},'');
    const update = () => {unit.textContent = state.events[choice.value] === 'seconds'
      ? 'Seconds or mm:ss' : state.events[choice.value];};
    choice.addEventListener('change',update);
    update();
    const row = div('row', field('Event',choice),
      field(unit,input('mark',state.events[event] === 'seconds' ? formatDecimal(value,2) : value,{required:true})), button('Remove',() => row.remove()));
    rows.append(row);
  }
  Object.entries(entries).forEach(([event,value]) => add(event,value));
  return el('fieldset',{},el('legend',{},title),rows,button('Add event',() => add(undefined,'')));
}
function eventValues(target) {
  const result = {};
  for (const row of target.querySelectorAll('.event-rows .row')) {
    const key = row.querySelector('[name=event]').value;
    if (key in result) throw new Error('Enter only one mark per event.');
    result[key] = row.querySelector('[name=mark]').value;
  }
  return result;
}
function sharingFields(name, title, description, selected, control) {
  return el('fieldset',{},el('legend',{},title),
    el('p',{class:'muted'},description),control,
    div('fields',Object.entries(labels).filter(([key]) => key !== 'athletic').map(([key,label]) =>
      el('label',{class:'check'},input(name,key,{type:'checkbox',checked:selected.includes(key)}),label))));
}

function athleteProfile(account) {
  const d = account.data;
  return [div('card', el('strong',{},labels.academic),
    el('span',{class:'score'},account.academic == null ? '—' : account.academic + '/100')),
    div('card section',
    el('h2',{},'Athlete profile'),
    el('p',{class:'muted'},'Choose what coaches can see in search and after you apply.'),
    form((data,target) => send('save',{
      ...data, marks:eventValues(target), discover:target.discover.checked,
      search_visible:new FormData(target).getAll('search_visible'),
      application_visible:new FormData(target).getAll('application_visible')
    },'Profile saved.'),
    div('fields',field('Display name',input('name',d.name,{required:true,maxlength:80})),
      field('Competition category',select('category',state.categories,d.category)),
      field('Target division',select('level',state.levels,d.level))),
    eventEditor('Personal bests',d.marks),
    div('fields',field('Unweighted GPA (4.0 scale)',input('gpa',formatGpa(d.gpa),{type:'number',min:0,max:4,step:.01})),
      field('SAT (optional)',input('sat',d.sat,{type:'number',min:400,max:1600})),
      field('ACT (optional)',input('act',d.act,{type:'number',min:1,max:36}))),
    el('fieldset',{},el('legend',{},'Recruiting details'),
      div('fields',
        field('High school',input('high_school',d.high_school,{maxlength:120})),
        field('Club team',input('club_team',d.club_team,{maxlength:120})),
        field('Hometown',input('hometown',d.hometown,{maxlength:120})),
        field('Graduation year',input('graduation_year',d.graduation_year,{type:'number',min:1900,max:9999})),
        field('Expected team season',input('expected_season',d.expected_season,{type:'number',min:1900,max:9999})))),
    el('fieldset',{},el('legend',{},'Optional recruiting contact'),
      div('fields',field('Email or other contact',input('contact',d.contact,{maxlength:120})),
        field('Phone number',input('phone',d.phone,{type:'tel',maxlength:40})))),
    sharingFields('search_visible','Coach search',
      'When listed, coaches who recruit your category can see your display name, category, and the information you select here.',
      d.search_visible,el('label',{class:'check block'},input('discover','yes',{type:'checkbox',checked:d.discover}),
        'List me in coach search')),
    sharingFields('application_visible','Submitted applications',
      'Programs you apply to can see your display name, category, expected team season, and the information you select here. Changes apply to existing applications.',
      d.application_visible),
    el('p',{class:'muted'},'Sharing event marks also shares event groups and can show athletic fit on an application. Sharing your program recruit score requires sharing any marks or academic index the program uses to calculate it.'),
    submit('Save profile')))];
}
function standardsSelector(program) {
  const control = select('category',state.categories,standardsCategory ?? program.category);
  for (const option of control.options) {
    option.textContent = option.value === 'Men' ? 'Men’s' : 'Women’s';
  }
  control.addEventListener('change',() => {standardsCategory = control.value;});
  return control;
}
function coachStandards(d) {
  const category = standardsSelector(d);
  const editors = Object.fromEntries(state.categories.map(key => {
    const {events = {}, scores = {}, margin = 10} = d.standards[key] ?? {};
    return [key,div('',
      eventEditor('Event cutoffs',events),
      div('fields',['academic','overall'].map(score =>
        field('Minimum '+labels[score].toLowerCase(),input(score,scores[score],{type:'number',min:0,max:100,step:'any'}))),
        field('Screening margin',input('margin',margin,{type:'number',min:0,max:100,step:'any',required:true}))))];
  }));
  const editor = div('',editors[category.value]);
  category.addEventListener('change',() => editor.replaceChildren(editors[category.value]));
  return div('card',el('h2',{},'Program standards'),
    el('p',{class:'muted'},'Save each category separately. Screening uses the athlete’s best matching event and your academic minimum if set. The margin uses score points or event percent shortfall.'),
    form((data,target) => send('save',{
      ...data, events:eventValues(target), scores:{academic:data.academic,overall:data.overall}
    },'Standards saved.'),
    field('Competition category',category),
    editor,submit('Save standards')));
}
const badge = (text, discipline) => el('span',{
  class:'tag ' + (text === 'Not currently viable' ? 'low' : text === 'Meets standards' ? 'good' : ''),
  'data-discipline':discipline
},text);
const disciplineBadge = discipline => badge(discipline, discipline);
const eventDiscipline = event => Object.keys(state.disciplines).find(
  discipline => state.disciplines[discipline].includes(event));
const eventBadge = (event, value) => badge(event + ' · ' + displayMark(event,value), eventDiscipline(event));

function metrics(item) {
  const parts = [
    ...(item.disciplines || []).map(disciplineBadge),
    ...Object.entries(item.scores || {}).filter(([key]) => labels[key]).map(([key,value]) =>
      badge(labels[key] + ' ' + (value == null ? 'unavailable' : value + '/100')))
  ];
  for (const [key,value] of Object.entries(item.details || {})) {
    if (key === 'marks') {
      parts.push(...Object.entries(value).map(([event,mark]) => eventBadge(event,mark)));
    } else if (labels[key] && value != null && value !== '') {
      parts.push(el('p',{class:'detail'},labels[key] + ' · ' + (key === 'gpa' ? formatGpa(value) : value)));
    }
  }
  return parts;
}
function profileLink(item, source) {
  return link(item.name,'#athlete/' + source + '/' + item.id);
}

function reviewIndicator() {
  return el('span',{class:'review-indicator',tabindex:0},el('span',{'aria-hidden':'true'},'!'),
    el('span',{class:'visually-hidden'},'Needs review'),
    el('span',{class:'review-tooltip','aria-hidden':'true'},'needs review'));
}

function reviewForm(item) {
  const status = select('review',statusOptions,item.review);
  if (!statusOptions.includes(item.review)) {
    status.prepend(el('option',{value:item.review,disabled:true},item.review));
    status.value = item.review;
  }
  const confirm = submit('Confirm');
  confirm.disabled = true;
  status.addEventListener('change',() => {confirm.disabled = status.value === item.review;});
  return form(data => send('review',{...data,id:item.id},'Review status saved.'),field('Status',status),confirm);
}

function profileFacts(details, fields) {
  return Object.entries(fields).flatMap(([key,label]) => {
    const value = details[key];
    return value == null || value === '' ? [] : [div('profile-fact',el('dt',{},label),
      el('dd',{},key === 'gpa' ? formatGpa(value) : value))];
  });
}

function profileScore(key, score) {
  return div('profile-score ' + key,el('span',{},labels[key]),
    el('strong',{},score == null ? '—' : score));
}

function coachProfile(account, source, id) {
  const submitted = account.submissions.find(item => item.id === id);
  const applicationView = source !== 'search';
  const item = applicationView ? submitted : account.athletes.find(athlete => athlete.id === id);
  const back = link(source === 'search' ? 'Back to athlete search' : source === 'team' ? 'Back to My Team' : 'Back to submissions',
    '#' + source,{class:'profile-back'});
  const title = heading('Athlete profile');
  if (!item) return [back,title,div('card',el('h2',{},'Profile unavailable'))];

  const seasons = account.roster[id] ?? [];
  const season = (source === 'team' ? seasons[0] : item.season) ?? seasons[0];
  const accepted = item.accepted_season != null;
  const onRoster = accepted && seasons.includes(item.accepted_season);
  const contacts = profileFacts(item.details,{contact:'Email or other contact',phone:'Phone number'});
  const background = profileFacts(item.details,{
    high_school:'High school',club_team:'Club team',hometown:'Hometown',graduation_year:'Graduation year',
    gpa:labels.gpa,sat:labels.sat,act:labels.act,
  });
  const marks = Object.entries(item.details.marks ?? {}).map(([event,mark]) => eventBadge(event,mark));
  const moreInfo = el('section',{id:'profile-info',class:'profile-info',hidden:true,'aria-label':'More athlete information'},
    background.length ? el('dl',{class:'profile-facts'},background) : null,
    marks.length ? div('profile-marks',el('h3',{},'Event marks'),marks) : null,
    item.scores.overall != null ? profileScore('overall',item.scores.overall) : null,
    item.status ? div('profile-screening',el('h3',{},'Screening'),badge(item.status)) : null,
    !background.length && !marks.length && item.scores.overall == null && !item.status
      ? el('p',{class:'muted'},'No additional details shared.') : null);
  const toggle = button('More Info',() => {
    const open = moreInfo.hidden;
    moreInfo.hidden = !open;
    toggle.setAttribute('aria-expanded',String(open));
    toggle.textContent = open ? 'Less Info' : 'More Info';
  },{'aria-controls':moreInfo.id,'aria-expanded':'false'});
  return [back,title,div('card recruit-profile',
    div('profile-header',
      div('profile-identity',el('h2',{},item.name),
        div('profile-tags',badge(item.category),item.disciplines.map(disciplineBadge))),
      applicationView ? div('profile-meta',
        div('profile-season',el('small',{},'Team season'),el('strong',{},season ?? '—')),
        item.needs_review ? reviewIndicator() : null) : null),
    div('profile-summary',profileScore('academic',item.scores.academic),profileScore('athletic',item.scores.athletic),toggle),
    moreInfo,
    el('section',{class:'profile-contact','aria-labelledby':'profile-contact-heading'},
      el('h3',{id:'profile-contact-heading'},'Contact Info'),
      contacts.length ? el('dl',{class:'profile-facts'},contacts) : el('p',{class:'muted'},'No contact information shared.')),
    applicationView ? div('profile-actions',reviewForm(item),
      accepted && !onRoster ? button('Add to My Team',() => send('roster-add',{id},'Added to My Team.'),{class:'primary'}) : null,
      onRoster ? el('p',{class:'muted'},'On your ' + item.accepted_season + ' roster') : null)
      : submitted ? link('View submitted application','#athlete/submissions/' + id) : null)];
}

function programPageEditor(program) {
  const page = program.page ?? {};
  const description = el('textarea',{name:'description',maxlength:3000,rows:6},page.description ?? '');
  return div('card',el('p',{class:'muted'},'Athletes can see this information when they open your program page.'),
    form(data => send('save-program-page',data,'Program page saved.'),
      div('fields',field('Program name',input('name',program.name,{required:true,maxlength:100})),
        field('Division',select('level',state.levels,program.level)),
        field('Location',input('location',page.location,{maxlength:120}))),
      field('About the program',description),
      field('Official website',input('website',page.website,{type:'url',maxlength:300,placeholder:'https://'})),
      submit('Save program page')));
}

function submitToProgram(account, program) {
  const sent = account.submissions.some(entry => entry.id === program.id);
  return button(sent ? 'Submitted' : 'Submit profile',() => {
    if (window.confirm('Share the information selected under Submitted applications with ' + program.name + '?')) {
      send('submit',{id:program.id},'Profile submitted.');
    }
  },{class:'primary',disabled:sent});
}

function collegeProfile(account, id) {
  const program = account.programs.find(item => item.id === id);
  const back = link('Back to programs','#programs');
  if (!program) return [back,heading('Program unavailable')];
  return [back,heading(program.name,program.location),
    div('card',badge(program.level),el('h2',{},'About the program'),
      el('p',{class:'program-description'},program.description || 'This program hasn’t posted a description yet.'),
      program.website ? link('Official website',program.website,{target:'_blank',rel:'noopener noreferrer'}) : null,
      div('section',submitToProgram(account,program)))];
}

function directory(account, coach) {
  const query = input('search','',{type:'search',placeholder:coach ? 'Name, event, or discipline' : 'Program name or division'});
  const results = div('results');
  function update() {
    const term = query.value.trim().toLowerCase();
    const items = (coach ? account.athletes : account.programs).filter(item =>
      [item.name,item.level,item.category,item.location,...Object.keys(item.details?.marks || {}),...(item.disciplines || [])]
        .some(value => value?.toLowerCase().includes(term)));
    results.replaceChildren(...items.map(item => {
      if (coach) return div('card',el('h3',{},profileLink(item,'search')),metrics(item));
      return div('card',el('h3',{},link(item.name,'#program/' + item.id)),badge(item.level),
        item.location ? el('p',{class:'muted'},item.location) : null,
        div('section',submitToProgram(account,item)));
    }));
    if (!items.length) results.append(el('p',{class:'muted'},'No matching results.'));
  }
  query.addEventListener('input',update);
  update();
  return [field(coach ? 'Search athletes' : 'Search programs',query),results];
}
function displayMark(event, value) {
  if (state.events[event] === 'seconds' && value >= 60) {
    const hundredths = Math.round(value * 100);
    return Math.floor(hundredths / 6000) + ':' + ((hundredths % 6000) / 100).toFixed(2).padStart(5,'0');
  }
  return state.events[event] === 'meters' ? value + ' m' : state.events[event] === 'points' ? value + ' pts' : formatDecimal(value,2) + ' s';
}

function coachDashboard(account) {
  const program = account.data;
  const category = standardsSelector(program);
  const contents = div('');
  function updateStandards() {
    const standards = program.standards[category.value];
    const events = Object.entries(standards?.events ?? {});
    const scores = Object.entries(standards?.scores ?? {});
    contents.replaceChildren(events.length || scores.length
      ? div('standard-grid',
          events.map(([event,value]) =>
            div('standard',badge(event,eventDiscipline(event)),el('strong',{},displayMark(event,value)))),
          scores.map(([score,value]) =>
            div('standard',badge(labels[score] + ' minimum'),el('strong',{},value))))
      : el('p',{class:'muted'},'No standards set for this category.'));
  }
  category.addEventListener('change',updateStandards);
  updateStandards();
  return [
    heading('Hello, ' + program.name, 'Coach dashboard'),
    div('standards card',
      div('section-title',el('h2',{},'Your declared standards'),link('Edit standards','#standards')),
      field('Competition category',category),
      contents,
      div('standards-track',el('span',{}),el('span',{}),el('span',{}))),
    div('quick-links',
      link('Submissions · ' + account.submissions.length,'#submissions'),
      link('My Team · ' + Object.keys(account.roster).length,'#team'),
      link('Find athletes','#search'))
  ];
}

function fitGauge(key, label, score) {
  const svg = (tag, attrs) => {
    const element = document.createElementNS('http://www.w3.org/2000/svg',tag);
    for (const [name,value] of Object.entries(attrs)) element.setAttribute(name,value);
    return element;
  };
  const arc = svg('svg',{class:'fit-arc',viewBox:'0 0 64 48','aria-hidden':'true'});
  arc.append(svg('path',{class:'fit-track',d:'M 11.2 44 A 24 24 0 1 1 52.8 44'}));
  if (score != null) {
    const angle = (150 + 2.4 * score) * Math.PI / 180;
    arc.append(svg('circle',{class:'fit-dot',r:3.5,
      cx:32 + 24 * Math.cos(angle),cy:32 + 24 * Math.sin(angle)}));
  }
  return div('recruit-score ' + key,div('fit-reading',arc,el('strong',{},score ?? '—')),
    el('small',{},label));
}

function coachList(account, team) {
  const items = team ? account.submissions.filter(item => account.roster[item.id]) : account.submissions;
  const yearFor = item => Number(item.created.slice(0,4));
  const disciplines = [...new Set(items.flatMap(item => item.disciplines))].sort();
  const seasons = [...new Set([currentYear, ...(team ? Object.values(account.roster).flat() : items.map(yearFor))])]
    .sort((a,b) => b-a);
  const year = select('season',seasons,team ? currentYear : seasons[0]);
  const filter = select('discipline',['All disciplines',...disciplines]);
  const sort = select('sort',team ? ['Name A–Z','Name Z–A'] :
    ['Most recent','Name A–Z','Highest athletic fit','Highest academic fit']);
  const list = el('ul',{class:'recruit-list'});
  function update() {
    const season = Number(year.value);
    const visible = items.filter(item =>
      (team ? account.roster[item.id]?.includes(season) : yearFor(item) === season) &&
      (filter.value === 'All disciplines' || item.disciplines.includes(filter.value)));
    if (sort.value.startsWith('Name')) {
      visible.sort((a,b) => a.name.localeCompare(b.name) * (sort.value === 'Name A–Z' ? 1 : -1));
    } else if (sort.value.startsWith('Highest')) {
      const key = sort.value === 'Highest academic fit' ? 'academic' : 'athletic';
      visible.sort((a,b) => (b.scores[key] ?? -1) - (a.scores[key] ?? -1));
    }
    list.replaceChildren(...visible.map(item => {
      const marks = Object.entries(item.details.marks || {}).map(([event,value]) => eventBadge(event,value));
      return el('li',{class:team ? 'recruit-row' : 'recruit-row applicant-row'},
        div('recruit-name',!team && item.needs_review ? reviewIndicator() : null,
          profileLink(item,team ? 'team' : 'submissions')),
        div('disciplines',item.disciplines.length ? item.disciplines.map(disciplineBadge) : badge('Unlisted')),
        team ? div('recruit-marks',marks.length ? marks : el('small',{},'No shared marks'))
             : div('recruit-scores',fitGauge('athletic','Athletic fit',item.scores.athletic),
               fitGauge('academic','Academic fit',item.scores.academic)),
        team ? button('Remove',() => {
          if (window.confirm('Remove ' + item.name + ' from the ' + season + ' roster?')) {
            send('roster-remove',{id:item.id,season},'Removed from My Team.');
          }
        },{'aria-label':'Remove ' + item.name + ' from the roster'}) : null);
    }));
    if (!visible.length) {
      list.append(el('li',{class:'card muted'},team
        ? 'No matching team members. Open a submission to add an athlete to your team.'
        : 'No matching submissions.'));
    }
  }
  [year,filter,sort].forEach(control => control.addEventListener('change',update));
  update();
  return [
    div('list-header',heading(team ? 'My Team' : 'My Applicants',team ? account.data.name : null),
      div('list-controls',field('Season',year),field('Filter',filter),field('Sort',sort))),
    list
  ];
}

function submissions(account) {
  if (!account.submissions.length) return div('card',el('p',{},'No submissions yet.'));
  return account.submissions.map(item => div('card',el('h3',{},item.name),
    badge(item.level),badge(item.accepted_season != null ? 'Offer accepted' : item.review),
    item.accepted_season != null ? el('p',{},'Team season · ' + item.accepted_season) : null,
    div('section actions',
      item.review === 'Offered' && item.accepted_season == null ? (item.season != null
        ? button('Accept offer for ' + item.season,() => send('accept-offer',{id:item.id},'Offer accepted.'),{class:'primary'})
        : link('Set your expected team season','#profile')) : null,
      button('Withdraw submission',() => {
      if (window.confirm('Withdraw your submission to ' + item.name + '?')) {
        send('withdraw',{id:item.id},'Submission withdrawn.');
      }
    }))));
}

function updateBrand() {
  brand.classList.toggle('brand-mark', Boolean(state?.account) || window.scrollY > 24);
}

function render() {
  app.setAttribute('aria-busy','false');
  const account = state.account;
  const hash = location.hash;
  updateBrand();
  themeToggle.hidden = Boolean(account);
  if (!account) {
    const signingIn = hash === '#signin' || hash === '#signup';
    navigation.replaceChildren(link('About','#about'),link('Sign up / Sign in','#signin',{class:'primary'}));
    app.replaceChildren(...(signingIn ? [auth()] : landing()));
    if (hash === '#about') document.querySelector('#about').scrollIntoView();
    return;
  }

  const coach = account.role === 'coach';
  const route = coach && hash.match(/^#athlete\/(search|submissions|team)\/(\d+)$/);
  const programRoute = !coach && hash.match(/^#program\/(\d+)$/);
  const pages = coach
    ? {dashboard:'Dashboard',submissions:'Submissions',team:'My Team',search:'Athlete search',standards:'Standards','edit-program':'Edit program page'}
    : {profile:'Profile',programs:'Programs',submissions:'Submissions'};
  const requested = route ? route[1] : programRoute ? 'programs' : hash.slice(1);
  const page = Object.hasOwn(pages,requested) ? requested : Object.keys(pages)[0];
  const navLink = ([key,title]) => link(title,'#' + key,{'aria-current':page === key ? 'page' : null});
  const mainLinks = coach ? Object.entries(pages).slice(0,3) : Object.entries(pages);
  navigation.replaceChildren(...mainLinks.map(navLink),
    el('details',{class:'account-menu'},
      el('summary',{'aria-label':'Account menu'},el('span',{class:'avatar','aria-hidden':'true'},account.data.name.trim()[0]?.toUpperCase() || '•')),
      div('account-dropdown',el('strong',{},account.data.name),
        coach ? Object.entries(pages).slice(3).map(navLink) : null,
        el('div',{class:'theme-options',role:'group','aria-label':'Appearance'},
          [['light','Light mode'],['dark','Dark mode']].map(([value,label]) =>
            el('button',{type:'button','data-theme-choice':value,
              'aria-pressed':String(document.documentElement.dataset.theme === value)},label))),
        button('Sign out',() => send('logout',{},'Signed out.')))));
  const content = {
    dashboard:() => coachDashboard(account),
    'edit-program':() => [heading('Edit program page'),programPageEditor(account.data)],
    standards:() => [heading('Standards'),coachStandards(account.data)],
    submissions:() => coach ? coachList(account,false) : [heading('Submissions'),submissions(account)],
    team:() => coachList(account,true),
    search:() => [heading('Athlete search'),directory(account,true)],
    profile:() => [heading(account.data.name,'Athlete dashboard'),athleteProfile(account)],
    programs:() => [heading('Programs'),directory(account,false)],
  };
  const view = route ? coachProfile(account,route[1],Number(route[2]))
    : programRoute ? collegeProfile(account,Number(programRoute[1])) : content[page]();
  app.replaceChildren(...view.flat(2));
}
function refresh() {
  load().catch(error => {app.setAttribute('aria-busy','false');say(error.message,true);});
}
window.addEventListener('hashchange',() => {
  say('');
  const hash = location.hash;
  const submissionsView = hash === '#submissions' || /^#athlete\/(submissions|team)\//.test(hash);
  if (!state || (state.account?.role === 'coach' && submissionsView)) refresh();
  else render();
  if (hash !== '#about') window.scrollTo(0,0);
});
window.addEventListener('scroll',updateBrand,{passive:true});
function dismissAccountMenu(event) {
  const menu = navigation.querySelector('.account-menu[open]');
  if (menu && !menu.contains(event.target)) menu.open = false;
}
// Native selects can open without dispatching a click.
document.addEventListener('pointerdown',dismissAccountMenu);
document.addEventListener('click',dismissAccountMenu);
refresh();
