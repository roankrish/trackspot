'use strict';

const app = document.querySelector('#app');
const notice = document.querySelector('#notice');
const navigation = document.querySelector('#navigation');
const brand = document.querySelector('.brand');
const currentYear = new Date().getFullYear();
const labels = {academic:'Academic index', overall:'Program recruit score',
  athletic:'Athletic fit', marks:'Event marks', gpa:'GPA', sat:'SAT', act:'ACT', contact:'Contact information'};
const statusOptions = ['Submitted', 'In review', 'Interested', 'Closed'];
let state, mode = 'athlete';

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
const field = (label, control) => el('label',{},label,control);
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
  const coach = !register && mode === 'coach';
  const title = register ? 'Create athlete account' : 'Sign in';
  const email = input('email','',{type:'email',required:true,autocomplete:'username'});
  const password = input('password','',{type:'password',required:true,maxlength:128,
    minlength:12,autocomplete:register ? 'new-password' : 'current-password'});
  const login = data => send(register ? 'register' : 'login',
    {...data,role:coach ? 'coach' : 'athlete'}, 'Signed in.');
  return div('auth', heading(title), !register ? div('role-switch',
    [['coach','For coaches'],['athlete','For athletes']].map(([key,label]) =>
      button(label, () => {mode = key; render();}, {'aria-pressed':mode === key}))) : null,
    div('card', form(login,
      register ? field('Display name', input('name','',{required:true,maxlength:80})) : null,
      register ? field('Competition category',select('category',state.categories)) : null,
      field('Email',email), field('Password',password), submit(register ? title : 'Sign in')),
    el('p',{class:'auth-footer'},register ? link('Already registered? Sign in','#signin')
      : link('New athlete? Sign up','#signup')),
    state.demo && !register ? button('Use demo credentials', () => {
      email.value = coach ? 'coach@example.test' : 'runner@example.test';
      password.value = 'track-demo-2026';
    },{class:'demo-button'}) : null));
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
      field(unit,input('mark',value,{required:true})), button('Remove',() => row.remove()));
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
function athleteProfile(account) {
  const d = account.data;
  return [div('card', el('strong',{},labels.academic),
    el('span',{class:'score'},account.academic == null ? '—' : account.academic + '/100')),
    div('card section',
    el('h2',{},'Athlete profile'),
    el('p',{class:'muted'},'Programs screen your submission using their own event and academic standards.'),
    form((data,target) => send('save',{
      ...data, marks:eventValues(target), discover:target.discover.checked,
      visible:[...target.querySelectorAll('[name=visible]:checked')].map(item => item.value)
    },'Profile saved.'),
    div('fields',field('Display name',input('name',d.name,{required:true,maxlength:80})),
      field('Competition category',select('category',state.categories,d.category)),
      field('Target division',select('level',state.levels,d.level))),
    eventEditor('Personal bests',d.marks),
    div('fields',field('Unweighted GPA (4.0 scale)',input('gpa',d.gpa,{type:'number',min:0,max:4,step:.01})),
      field('SAT (optional)',input('sat',d.sat,{type:'number',min:400,max:1600})),
      field('ACT (optional)',input('act',d.act,{type:'number',min:1,max:36}))),
    field('Optional recruiting contact',input('contact',d.contact,{maxlength:120})),
    el('fieldset',{},el('legend',{},'Profile visibility'),
      el('p',{class:'muted'},'Discovery is limited to signed-in coaches in your competition category. Submitting always shares your program recruit score with the receiving coach. Other details follow your sharing settings.'),
      el('label',{class:'check block'}, input('discover','yes',{type:'checkbox',checked:d.discover}), 'List me in coach search'),
      div('fields',Object.entries(labels).filter(([key]) => key !== 'athletic').map(([key,title]) => el('label',{class:'check'},
        input('visible',key,{type:'checkbox',checked:d.visible.includes(key)}),
        key === 'overall' ? 'Program recruit score in coach search' : title)))),
    submit('Save profile')))];
}
function coachStandards(d) {
  return div('card',el('h2',{},'Program standards'),
    el('p',{class:'muted'},'Add standards for every event you recruit for. Screening uses the athlete’s best match among events you both list, plus your academic minimum if set. The margin uses score points or event percent shortfall.'),
    form((data,target) => send('save',{
      ...data, events:eventValues(target), scores:{academic:data.academic,overall:data.overall}
    },'Standards saved.'),
    div('fields',field('Program name',input('name',d.name,{required:true,maxlength:100})),
      field('Competition category',select('category',state.categories,d.category)),
      field('Division',select('level',state.levels,d.level))),
    eventEditor('Event cutoffs',d.events),
    div('fields',['academic','overall'].map(key =>
      field('Minimum '+labels[key].toLowerCase(),input(key,d.scores[key],{type:'number',min:0,max:100,step:'any'}))),
      field('Screening margin',input('margin',d.margin,{type:'number',min:0,max:100,step:'any',required:true}))),
    submit('Save standards')));
}
const badge = text => el('span',{class:'tag '+(text === 'Not currently viable' ? 'low' : text === 'Meets standards' ? 'good' : '')},text);
function metrics(item) {
  const parts = [
    ...(item.disciplines || []).map(badge),
    ...Object.entries(item.scores || {}).filter(([key]) => labels[key]).map(([key,value]) =>
      badge(labels[key] + ' ' + (value == null ? 'unavailable' : value + '/100')))
  ];
  for (const [key,value] of Object.entries(item.details || {})) {
    if (key === 'marks') {
      parts.push(...Object.entries(value).map(([event,mark]) => badge(event + ' · ' + mark + ' ' + state.events[event])));
    } else if (value !== null && value !== '') {
      parts.push(el('p',{class:'detail'},labels[key] + ' · ' + value));
    }
  }
  return parts;
}
function profileLink(item, source) {
  return link(item.name,'#athlete/' + source + '/' + item.id);
}

function reviewForm(item) {
  return form(data => send('review',{...data,id:item.id},'Review status saved.'),
    field('Review status',select('review',statusOptions,item.review)),submit('Update status'));
}

function coachProfile(account, source, id) {
  const submitted = account.submissions.find(item => item.id === id);
  const discovered = account.athletes.find(item => item.id === id);
  const item = submitted || (source === 'search' ? discovered : null);
  const back = el('a',{href:'#' + source},source === 'search' ? 'Back to athlete search' : source === 'team' ? 'Back to My Team' : 'Back to submissions');
  if (!item) return div('card',back,el('h2',{},'Profile unavailable'));
  const details = metrics(item);
  const rosterForm = submitted && form(data => send('roster-add',{id,season:data.season},'Added to My Team.'),
    field('Season',input('season',currentYear,{type:'number',min:1900,max:9999,required:true})),
    submit('Add to My Team'));
  return div('card',back,el('h2',{},item.name),badge(item.category),
    submitted ? [badge(item.status),badge(item.review)] : [],
    el('section',{class:'section','aria-label':'Shared profile details'},
      details.length ? details : el('p',{class:'muted'},'No metrics shared.')),
    submitted ? div('profile-actions',reviewForm(item),rosterForm) : null);
}

function directory(account, coach) {
  const query = input('search','',{type:'search',placeholder:coach ? 'Name, event, or discipline' : 'Program name or division'});
  const results = div('results');
  function update() {
    const term = query.value.trim().toLowerCase();
    const items = (coach ? account.athletes : account.programs).filter(item =>
      [item.name,item.level,item.category,...Object.keys(item.details?.marks || {}),...(item.disciplines || [])]
        .some(value => value?.toLowerCase().includes(term)));
    results.replaceChildren(...items.map(item => {
      if (coach) return div('card',el('h3',{},profileLink(item,'search')),metrics(item));
      const sent = account.submissions.some(entry => entry.id === item.id);
      return div('card',el('h3',{},item.name),badge(item.level),badge(item.category),
        el('p',{class:'muted'},Object.entries(item.events).map(([event,mark]) =>
          event + ' · ' + mark + ' ' + state.events[event]).join('  |  ') || 'No event cutoffs entered.'),
        Object.entries(item.scores || {}).filter(([key]) => labels[key]).map(([key,value]) => badge(labels[key] + ' minimum ' + value)),
        div('section',button(sent ? 'Submitted' : 'Submit profile',() => {
          if (window.confirm('Share your program recruit score and selected details with ' + item.name + '?')) {
            send('submit',{id:item.id},'Profile submitted.');
          }
        },{class:'primary',disabled:sent})));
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
  return state.events[event] === 'meters' ? value + ' m' : state.events[event] === 'points' ? value + ' pts' : value + ' s';
}

function coachDashboard(account) {
  const program = account.data;
  const standards = Object.entries(program.events);
  return [
    heading('Hello, ' + program.name, 'Coach dashboard'),
    div('standards card',
      div('section-title',el('h2',{},'Your declared standards'),link('Edit standards','#standards')),
      standards.length ? div('standard-grid', standards.map(([event,value]) =>
        div('standard',el('span',{},event),el('strong',{},displayMark(event,value)))))
        : el('p',{class:'muted'},'Add the standards you use to screen recruits.'),
      div('standards-track',el('span',{}),el('span',{}),el('span',{}))),
    div('quick-links',
      link('Submissions · ' + account.submissions.length,'#submissions'),
      link('My Team · ' + Object.keys(account.roster).length,'#team'),
      link('Find athletes','#search'))
  ];
}

function coachList(account, team) {
  const items = team ? account.submissions.filter(item => account.roster[item.id]) : account.submissions;
  const yearFor = item => Number(item.created.slice(0,4));
  const disciplines = [...new Set(items.flatMap(item => item.disciplines))].sort();
  const seasons = [...new Set([currentYear, ...(team ? Object.values(account.roster).flat() : items.map(yearFor))])]
    .sort((a,b) => b-a);
  const year = select('season',seasons,team ? currentYear : seasons[0]);
  const filter = select('discipline',['All disciplines',...disciplines]);
  const sort = select('sort',team ? ['Name A–Z','Name Z–A'] : ['Most recent','Name A–Z','Highest athletic fit']);
  const list = el('ul',{class:'recruit-list'});
  function update() {
    const season = Number(year.value);
    const visible = items.filter(item =>
      (team ? account.roster[item.id]?.includes(season) : yearFor(item) === season) &&
      (filter.value === 'All disciplines' || item.disciplines.includes(filter.value)));
    if (sort.value.startsWith('Name')) {
      visible.sort((a,b) => a.name.localeCompare(b.name) * (sort.value === 'Name A–Z' ? 1 : -1));
    } else if (sort.value === 'Highest athletic fit') {
      visible.sort((a,b) => (b.scores.athletic ?? -1) - (a.scores.athletic ?? -1));
    }
    list.replaceChildren(...visible.map(item => {
      const marks = Object.entries(item.details.marks || {}).map(([event,value]) =>
        el('span',{}, event + ' · ' + displayMark(event,value)));
      return el('li',{class:'recruit-row'},
        div('recruit-name',profileLink(item,team ? 'team' : 'submissions'),
          team ? null : el('small',{},item.review)),
        div('disciplines',item.disciplines.length ? item.disciplines.map(badge) : badge('Unlisted')),
        team ? div('recruit-marks',marks.length ? marks : el('small',{},'No shared marks'))
             : div('recruit-scores', [['athletic','Athletic fit'],['academic','Academic']].map(([key,label]) =>
               div('recruit-score',el('strong',{},item.scores[key] ?? '—'),el('small',{},label)))),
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
    badge(item.level),badge(item.status),badge(item.review),metrics(item),
    div('section',button('Withdraw submission',() => {
      if (window.confirm('Withdraw your submission to ' + item.name + '?')) {
        send('withdraw',{id:item.id},'Submission withdrawn.');
      }
    }))));
}

function render() {
  app.setAttribute('aria-busy','false');
  const account = state.account;
  const hash = location.hash;
  brand.classList.toggle('brand-mark', account?.role === 'coach');
  if (!account) {
    const signingIn = hash === '#signin' || hash === '#signup';
    navigation.replaceChildren(link('About','#about'),link('Sign up / Sign in','#signin',{class:'primary'}));
    app.replaceChildren(...(signingIn ? [auth()] : landing()));
    if (hash === '#about') document.querySelector('#about').scrollIntoView();
    return;
  }

  const coach = account.role === 'coach';
  const route = coach && hash.match(/^#athlete\/(search|submissions|team)\/(\d+)$/);
  const pages = coach
    ? {dashboard:'Dashboard',submissions:'Submissions',team:'My Team',search:'Athlete search',standards:'Standards'}
    : {profile:'Profile',programs:'Programs',submissions:'Submissions'};
  const requested = route ? route[1] : hash.slice(1);
  const page = Object.hasOwn(pages,requested) ? requested : Object.keys(pages)[0];
  const navLink = ([key,title]) => link(title,'#' + key,{'aria-current':page === key ? 'page' : null});
  const mainLinks = coach ? Object.entries(pages).slice(0,3) : Object.entries(pages);
  navigation.replaceChildren(...mainLinks.map(navLink),
    el('details',{class:'account-menu'},
      el('summary',{'aria-label':'Account menu'},el('span',{class:'avatar','aria-hidden':'true'},account.data.name.trim()[0]?.toUpperCase() || '•')),
      div('account-dropdown',el('strong',{},account.data.name),
        coach ? Object.entries(pages).slice(3).map(navLink) : null,
        button('Sign out',() => send('logout',{},'Signed out.')))));
  const content = {
    dashboard:() => coachDashboard(account),
    standards:() => [heading('Standards'),coachStandards(account.data)],
    submissions:() => coach ? coachList(account,false) : [heading('Submissions'),submissions(account)],
    team:() => coachList(account,true),
    search:() => [heading('Athlete search'),directory(account,true)],
    profile:() => [heading(account.data.name,'Athlete dashboard'),athleteProfile(account)],
    programs:() => [heading('Programs'),directory(account,false)],
  };
  const view = route ? [heading('Athlete profile'),coachProfile(account,route[1],Number(route[2]))] : content[page]();
  app.replaceChildren(...view.flat(2));
}
function refresh() {
  load().catch(error => {app.setAttribute('aria-busy','false');say(error.message,true);});
}
window.addEventListener('hashchange',() => {
  say('');
  if (state) render();
  else refresh();
  if (location.hash !== '#about') window.scrollTo(0,0);
});
refresh();
