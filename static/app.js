'use strict';

const app = document.querySelector('#app');
const notice = document.querySelector('#notice');
const labels = {academic:'Academic index', overall:'Program recruit score',
  marks:'Event marks', gpa:'GPA', sat:'SAT', act:'ACT', contact:'Contact information'};
const statusOptions = ['Submitted', 'In review', 'Interested', 'Closed'];
let state, page = '', mode = 'athlete';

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
const heading = (text, detail) => div('hero', el('span',{class:'eyebrow'}, 'TRACK & FIELD RECRUITING'),
  el('h1',{},text), el('p',{},detail));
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

function auth() {
  const register = mode === 'register';
  const coach = mode === 'coach';
  const title = register ? 'Create athlete account' : coach ? 'Coach sign-in' : 'Athlete sign-in';
  const email = input('email','',{type:'email',required:true,autocomplete:'username'});
  const password = input('password','',{type:'password',required:true,maxlength:128,
    minlength:12,autocomplete:register ? 'new-password' : 'current-password'});
  const login = data => send(register ? 'register' : 'login',
    {...data,role:coach ? 'coach' : 'athlete'}, 'Signed in.');
  return [heading('Recruit Tracker', 'Manage track and field marks, compare program standards, and follow recruiting submissions.'),
    div('actions', [['athlete','Athlete sign-in'],['coach','Coach sign-in'],['register','Create athlete account']]
      .map(([key,title]) => button(title, () => {mode = key; render();}, {'aria-pressed':mode === key}))),
    div('card auth', el('h2',{},title), form(login,
      register ? field('Display name', input('name','',{required:true,maxlength:80})) : null,
      register ? field('Competition category',select('category',state.categories)) : null,
      field('Email',email), field('Password',password), submit(title)),
    state.demo && !register ? el('p',{class:'section muted'}, 'Sample data only. ',
      button('Use demo credentials', () => {
        email.value = coach ? 'coach@example.test' : 'runner@example.test';
        password.value = 'track-demo-2026';
      })) : null)];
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
      div('fields',Object.entries(labels).map(([key,title]) => el('label',{class:'check'},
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
  return el('a',{href:'#athlete/' + source + '/' + item.id},item.name);
}

function reviewForm(item) {
  return form(data => send('review',{...data,id:item.id},'Review status saved.'),
    field('Review status',select('review',statusOptions,item.review)),submit('Update status'));
}

function coachProfile(account, source, id) {
  const submitted = account.submissions.find(item => item.id === id);
  const discovered = account.athletes.find(item => item.id === id);
  const item = submitted || (source === 'search' ? discovered : null);
  const back = el('a',{href:'#' + source},source === 'search' ? 'Back to athlete search' : 'Back to submissions');
  if (!item) return div('card',back,el('h2',{},'Profile unavailable'));
  const details = metrics(item);
  return div('card',back,el('h2',{},item.name),badge(item.category),
    submitted ? [badge(item.status),badge(item.review)] : [],
    el('section',{class:'section','aria-label':'Shared profile details'},
      details.length ? details : el('p',{class:'muted'},'No metrics shared.')),
    submitted ? reviewForm(item) : null);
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
function submissions(account, coach) {
  if (!account.submissions.length) return div('card',el('p',{},'No submissions yet.'));
  return account.submissions.map(item => div('card',el('h3',{},coach ? profileLink(item,'submissions') : item.name),
    badge(item.level),badge(item.status),badge(item.review),metrics(item),
    coach ? reviewForm(item)
      : div('section',button('Withdraw submission',() => {
        if (window.confirm('Withdraw your submission to ' + item.name + '?')) {
          send('withdraw',{id:item.id},'Submission withdrawn.');
        }
      }))));
}
function render() {
  app.setAttribute('aria-busy','false');
  const account = state.account;
  if (!account) {
    page = '';
    app.replaceChildren(...auth());
    return;
  }
  const coach = account.role === 'coach';
  const pages = coach ? ['Standards','Submissions','Athlete search'] : ['Profile','Programs','Submissions'];
  const route = coach && location.hash.match(/^#athlete\/(search|submissions)\/(\d+)$/);
  if (coach && (route?.[1] === 'search' || location.hash === '#search')) page = 'Athlete search';
  if (coach && (route?.[1] === 'submissions' || location.hash === '#submissions')) page = 'Submissions';
  if (!pages.includes(page)) page = pages[0];
  const nav = el('nav',{'aria-label':'Dashboard'},
    pages.map(title => button(title,() => {
      history.replaceState(null,'',location.pathname + location.search);
      page = title;
      say('');
      render();
    },{'aria-pressed':page === title})),
    button('Sign out',() => send('logout',{},'Signed out.'),{class:'signout'}));
  const content = {
    Standards:() => coachStandards(account.data),
    Submissions:() => submissions(account,coach),
    'Athlete search':() => directory(account,true),
    Profile:() => athleteProfile(account),
    Programs:() => directory(account,false),
  };
  app.replaceChildren(heading(account.data.name,coach ? 'Coach dashboard' : 'Athlete dashboard'),
    nav, state.demo ? el('p',{class:'muted'},'Demo program and athlete profiles.') : '',
    el('section',{'aria-label':route ? 'Athlete profile' : page},
      route ? coachProfile(account,route[1],Number(route[2])) : content[page]()));
}
function refresh() {
  load().catch(error => {app.setAttribute('aria-busy','false');say(error.message,true);});
}
window.addEventListener('hashchange',refresh);
refresh();
