'use strict';

const app = document.querySelector('#app');
const notice = document.querySelector('#notice');
const navigation = document.querySelector('#navigation');
const brand = document.querySelector('.brand');
const themeToggle = document.querySelector('#theme-toggle');
const currentYear = new Date().getFullYear();
const labels = {academic:'Academic index', overall:'Program recruit score',
  athletic:'Scoring', marks:'Event marks', gpa:'GPA', sat:'SAT', act:'ACT', contact:'Contact information',
  background:'Athlete background', height_inches:'Height'};
const statusOptions = ['Submitted', 'Interested', 'Closed', 'Offered'];
const trackSeasons = {indoor:'Indoor', outdoor:'Outdoor'};
const benchmarkTiers = {conference:'Conference final', regional:'Regional advancement', division:'Division final'};
let state, mode = 'athlete', standardsCategory, issuedCode;
let passwordRecovery = {email:'',enterCode:false,signIn:'#signin'};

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
function svg(tag, attrs, ...children) {
  const element = document.createElementNS('http://www.w3.org/2000/svg',tag);
  for (const [name,value] of Object.entries(attrs)) element.setAttribute(name,value);
  element.append(...children);
  return element;
}
const iconPaths = {
  check:'M5 12.5l4.5 4.5L19 7.5', inbox:'M4 13l2.5-8h11L20 13v6H4zM4 13h5l1 2.5h4l1-2.5h5',
  person:'M12 12a4 4 0 1 0 0-8 4 4 0 0 0 0 8zM4.5 20c1-4 4-5.5 7.5-5.5M18 14v6M15 17h6',
  calendar:'M5 6h14v14H5zM5 10.5h14M9 3.5V8M15 3.5V8', arrow:'M5 12h14M13 6l6 6-6 6',
  call:'M6 4h3.5l1.5 4-2 1.6a11 11 0 0 0 5.4 5.4L16 13l4 1.500V18a2 2 0 0 1-2 2A14 14 0 0 1 4 6a2 2 0 0 1 2-2z',
  message:'M4 5h16v11H11l-4.500 4v-4H4z', meet:'M6 21V4M6 5h12l-2.500 4L18 13H6',
  application:'M6 3.500h8l4 4V20.500H6zM14 3.500v4h4M9 12h6M9 16h6', lock:'M6 11h12v9H6zM8.500 11V8a3.500 3.500 0 0 1 7 0v3'
};
iconPaths.visit = iconPaths.calendar;
const icon = name => svg('svg',{class:'icon',viewBox:'0 0 24 24','aria-hidden':'true'},svg('path',{d:iconPaths[name]}));
const plural = (count, one, many = one + 's') => `${count} ${count === 1 ? one : many}`;
const div = (cls, ...children) => el('div', {class:cls}, ...children);
const button = (text, click, attrs = {}) => el('button', {type:'button', onclick:click, ...attrs}, text);
const heading = (text, detail) => div('page-heading', el('h1',{},text),
  detail ? el('p',{class:'muted'},detail) : null);
const link = (text, href, attrs = {}) => el('a',{href,...attrs},...[text].flat());
const field = (label, control) => el('label',{},label,
  control.tagName === 'SELECT' ? el('span',{class:'select-control'},control) : control);
const input = (name, value = '', attrs = {}) => el('input',{name,value,...attrs});
// Shared states. Every page uses these for missing, pending, and failed content.
const emptyState = (title, detail, action) => div('card state-card',
  el('span',{class:'state-icon','aria-hidden':'true'},'–'),el('h2',{},title),
  detail ? el('p',{class:'muted'},detail) : null,action ? div('actions',action) : null);
const errorState = (title, detail, retry) => el('div',{class:'card state-card is-error',role:'alert'},
  el('span',{class:'state-icon','aria-hidden':'true'},'!'),el('h2',{},title),el('p',{},detail),
  retry ? div('actions',button('Try again',retry,{class:'primary'})) : null);
const loadingState = (label = 'Loading…') => el('div',{class:'loading-state',role:'status'},
  el('span',{class:'visually-hidden'},label),div('loading-bar'),div('loading-bar'),div('loading-bar'));
function select(name, options, value) {
  const control = el('select',{name}, options.map(choice => el('option',{value:choice}, choice)));
  if (value != null) control.value = value;
  return control;
}
function say(message, error = false) {
  notice.className = 'wrap notice' + (error ? ' error' : '');
  notice.textContent = message;
}
// Browsers describe a lost connection as "Failed to fetch".
const request = (url, options) => fetch(url,options).catch(() => {
  throw new Error('TrackSpot couldn’t be reached. Check your connection and try again.');
});
async function load() {
  const response = await request('/api/state');
  if (!response.ok) throw new Error('Could not load the tracker.');
  state = await response.json();
  if (state.account?.role !== 'coach') standardsCategory = undefined;
  if (state.account?.role !== 'administrator') issuedCode = undefined;
  if (!state.account) {
    resetTimeline();
    resetFinder();
  }
  render();
}
async function post(action, data) {
  const response = await request('/api/' + action, {
    method:'POST', headers:{'Content-Type':'application/json'}, body:JSON.stringify(data)
  });
  const payload = await response.json();
  if (!response.ok) throw new Error(payload.error);
  return payload;
}
async function send(action, data, success, onSuccess) {
  say('');
  try {
    const payload = await post(action,data);
    if (action === 'logout') history.replaceState(null, '', location.pathname + location.search);
    onSuccess?.(payload);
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
  const hash = location.hash;
  const coachSignup = hash === '#coach-signup';
  const adminSignIn = hash === '#admin-signin';
  const title = coachSignup ? 'Create coach account' : adminSignIn ? 'Administrator sign in' : 'Sign in';
  const email = emailInput('username');
  const password = passwordInput('password',coachSignup ? 'new-password' : 'current-password');
  const forgot = coachSignup ? null : link('Forgot password?','#forgot-password',{class:'forgot-password',onclick:() => {
    passwordRecovery = {email:email.value,enterCode:false,signIn:hash};
  }});
  const login = data => send(coachSignup ? 'register-coach' : 'login',
    {...data,role:adminSignIn ? 'administrator' : mode}, coachSignup ? 'Coach account verified.' : 'Signed in.');
  const roles = [['coach','For coaches'],['athlete','For athletes']].map(([key,label]) =>
    button(label, () => {
      mode = key;
      roles.forEach(control =>
        control.setAttribute('aria-pressed', String(control.dataset.role === mode)));
    }, {'data-role':key, 'aria-pressed':String(mode === key)}));
  return div('auth', heading(title), !coachSignup && !adminSignIn ? el('div',{
    class:'role-switch', role:'group', 'aria-label':'Sign-in role'
  }, roles) : null,
    div('card', coachSignup ? el('p',{class:'muted'},'Use the email address that received your verification code.') : null,
    form(login,
      field('Email',email), coachSignup ? codeField() : null,
      div('password-field',field('Password',password),forgot), submit(title === 'Administrator sign in' ? 'Sign in' : title))),
    div('auth-footer',
      coachSignup || adminSignIn ? link('Back to sign in','#signin',coachSignup ? {onclick:() => { mode = 'coach'; }} : {}) : [
        link('Athlete sign-up','#signup'), link('Coach sign-up','#coach-signup')],
      coachSignup ? link('Request a verification code','#coach-request') : null),
    state.demo && !coachSignup ? button('Use demo credentials', () => {
      email.value = adminSignIn ? 'admin@example.test' : mode === 'coach' ? 'coach@example.test' : 'runner@example.test';
      password.value = 'track-demo-2026';
    },{class:'demo-button'}) : null);
}

const emailInput = (autocomplete = 'email') => input('email','',{type:'email',required:true,maxlength:254,autocomplete});
const passwordInput = (name, autocomplete = 'new-password') => input(name,'',{
  type:'password',required:true,minlength:12,maxlength:128,autocomplete});
const codeField = () => field('Verification code',input('code','',{
  required:true,maxlength:64,autocomplete:'one-time-code',spellcheck:'false'}));

function athleteSignupPage() {
  if (!state.athlete_signup) {
    return div('auth',heading('Create athlete account'),div('card',
      el('p',{role:'alert'},'This TrackSpot server is still running an older version. Restart it in Terminal, then reload this page.')),
      div('auth-footer',link('Back to sign in','#signin')));
  }
  const email = emailInput('username');
  const demoLink = div('auth-footer');
  const request = async data => {
    say('');
    demoLink.replaceChildren();
    const result = await post('request-athlete-verification',data);
    if (result.demo_verification_link) {
      demoLink.append(link('Open demo verification link',result.demo_verification_link,{class:'primary'}));
      say('Your demo link is ready. It was also printed in Terminal.');
    } else {
      say('If this email is available for signup, you’ll receive a verification link.');
    }
  };
  return div('auth',heading('Create athlete account'),div('card',
    el('p',{class:'muted'},'We’ll send a link to verify your email and finish creating your account.'),
    state.demo ? el('p',{class:'muted'},'Use a fictional .test email for a new demo account.') : null,
    form(request,field('Email',email),submit('Send verification link')),
    state.demo ? demoLink : null),
    div('auth-footer',link('Back to sign in','#signin')));
}

function athleteVerificationPage(token, signedIn) {
  const card = div('card');
  if (signedIn) {
    card.append(el('p',{},'Sign out to finish creating your athlete account.'),
      button('Sign out and continue',() => send('logout',{},'Signed out.',() => {
        history.replaceState(null,'','#verify-athlete/' + token);
      }),{class:'primary'}));
  } else {
    card.append(el('p',{class:'muted',role:'status'},'Checking your verification link…'));
    post('check-athlete-link',{verification_token:token}).then(({email}) => {
      card.replaceChildren(el('p',{},'Choose a display name and password to finish setting up your account.'),
        form(data => send('register',{...data,verification_token:token},'Email verified. You can now set up your athlete profile.',() => {
          mode = 'athlete';
          history.replaceState(null,'','#profile');
        }),
        field('Account email',input('email',email,{type:'email',readonly:true,autocomplete:'username'})),
        field('Display name',input('name','',{required:true,maxlength:80,autocomplete:'nickname'})),
        field('Competition category',select('category',state.categories)),
        field('Password',passwordInput('password')),submit('Create athlete account')));
    }).catch(error => card.replaceChildren(el('p',{role:'alert'},error.message),
      link('Request a new verification link','#signup')));
  }
  return div('auth',heading('Finish athlete signup'),card);
}

function passwordResetPage() {
  const {email: savedEmail, enterCode, signIn} = passwordRecovery;
  const email = emailInput('username');
  email.value = savedEmail;
  const toggleStep = button(enterCode ? 'Request a new code' : 'I already have a code', () => {
    passwordRecovery = {email:email.value,enterCode:!enterCode,signIn};
    say('');
    render();
    app.querySelector('input[name="email"]').focus();
  },{class:'text-button'});
  const requestCode = data => send('request-password-reset',data,
    'If an account uses that email, a six-digit code is on its way.',() => {
      passwordRecovery = {email:data.email,enterCode:true,signIn};
    });
  const reset = ({email,code,password,confirmation}) => {
    if (password !== confirmation) throw new Error('The passwords do not match.');
    return send('reset-password',{email,code,password},'Password updated. Sign in with your new password.',() => {
      passwordRecovery = {email:'',enterCode:false,signIn:'#signin'};
      if (location.hash === '#forgot-password') history.replaceState(null,'',signIn);
    });
  };
  return div('auth',heading('Reset your password'),div('card',
    el('p',{class:'muted'},enterCode ? 'Enter the six-digit code and choose a new password. The code expires after 10 minutes.'
      : 'Enter the email on your account to request a six-digit code.'),
    state.demo ? el('p',{class:'muted'},'In demo mode, codes for .test accounts appear in the Terminal running TrackSpot.') : null,
    enterCode ? form(reset,field('Account email',email),
      field('Six-digit code',input('code','',{required:true,maxlength:6,pattern:'[0-9]{6}',inputmode:'numeric',autocomplete:'one-time-code'})),
      field('New password',passwordInput('password')),
      field('Confirm new password',passwordInput('confirmation')),submit('Reset password'))
      : form(requestCode,field('Account email',email),submit('Email a code'))),
    div('auth-footer',link('Back to sign in',signIn),toggleStep));
}

function coachRequestPage(account) {
  const email = account?.data.email;
  return div('auth', heading('Request a coach verification code'),
    div('card',el('p',{class:'muted'},'The administrator will review your coaching affiliation and email you a code after approval.'),
      form(data => send('request-coach-code',{...data,email:email ?? data.email},'Request submitted for review.'),
        field('Full name',input('name','',{required:true,maxlength:80,autocomplete:'name'})),
        email ? el('p',{},email) : field('School email',emailInput()),
        field('School',input('school',account?.data.name,{required:true,maxlength:100,autocomplete:'organization'})),
        submit('Request code')),
      div('auth-footer',link('I have a verification code',email ? '#verify' : '#coach-signup'))));
}

function verifyCoachPage(account) {
  return div('auth',heading('Verify your coach account'),div('card',
    el('p',{class:'muted'},'Enter the code issued for ' + account.data.email + ' to access your program.'),
    form(data => send('verify-coach',data,'Coach account verified.'),codeField(),submit('Verify account')),
    div('auth-footer',link('Request a verification code','#coach-request'))));
}

function dateTime(seconds) {
  const date = new Date(seconds * 1000);
  return el('time',{datetime:date.toISOString()},new Intl.DateTimeFormat(undefined,{
    dateStyle:'medium',timeStyle:'short'
  }).format(date));
}

function supportPage(account) {
  return [heading('Technical support'),div('card',el('h2',{},'Report an issue'),
    el('p',{class:'muted'},'Describe what happened and what you expected. Leave out passwords, verification codes, and private athlete information.'),
    form(data => send('report-issue',data,'Issue reported.'),
      account ? null : field('Contact email',emailInput()),
      field('Subject',input('subject','',{required:true,maxlength:120})),
      field('What happened?',el('textarea',{name:'description',required:true,maxlength:3000,rows:5})),
      submit('Send report'))),
    account ? el('section',{class:'section'},el('h2',{},'Your reports'),
      account.issues.length ? account.issues.map(issue => issueCard(issue))
        : el('p',{class:'muted'},'You haven’t reported any issues.'))
      : div('support-footer',link('Back to sign in','#signin'),
        link('Administrator sign in','#admin-signin',{class:'muted'}))];
}

function issueCard(issue, admin = false) {
  return el('article',{class:'card'},el('h3',{},issue.subject),badge(issue.status),
    el('p',{class:'muted'},'Reported ',dateTime(issue.created),admin ? ' · ' + issue.email : null),
    el('p',{class:'program-description'},issue.description),
    admin ? form(data => send('update-issue',{id:issue.id,...data},'Issue updated.'),
      field('Status',select('status',state.support_statuses,issue.status)),
      field(issue.signed_in ? 'Reply visible to the reporter' : 'Reply to send by email',
        el('textarea',{name:'reply',maxlength:3000,rows:3},issue.reply)),
      issue.signed_in ? null : el('p',{class:'muted'},'This report came from a guest. Send any reply separately to the contact email.'),
      submit('Save issue'))
      : issue.reply ? div('section',el('h4',{},'Administrator reply'),el('p',{class:'program-description'},issue.reply)) : null);
}

function administratorIssues(account) {
  return [heading('Technical issues'),account.issues.length ? account.issues.map(issue => issueCard(issue,true))
    : div('card',el('p',{class:'muted'},'No issues have been reported.'))];
}

function codeReceipt({code,email}) {
  const value = input('issued-code',code,{readonly:true,spellcheck:'false'});
  return div('card issued-code',el('h2',{},'Verification code created'),
    el('p',{},'Send this code to ',el('strong',{},email),'. It expires in 7 days and can only be used once.'),
    field('Verification code',value),
    div('actions section',button('Copy code',async () => {
      try {
        await navigator.clipboard.writeText(code);
        say('Code copied.');
      } catch {
        value.focus();
        value.select();
        say('Code selected. Use your device’s copy command.');
      }
    },{class:'primary'}),button('Dismiss',() => { issuedCode = undefined; render(); })));
}

function administratorCodes(account) {
  const email = emailInput();
  const school = input('school','',{required:true,maxlength:100});
  const pending = account.requests.filter(item => item.status === 'Pending');
  const handled = account.requests.filter(item => item.status !== 'Pending');
  const requestCard = item => el('li',{},el('strong',{},item.name),
    el('p',{},item.school,' · ',item.email),el('p',{class:'muted'},dateTime(item.created)),
    item.status === 'Pending' ? div('actions',button('Use request',() => {
      email.value = item.email;
      school.value = item.school;
      school.focus();
    }),button('Decline',() => send('decline-coach-request',{id:item.id},'Request declined.'))) : badge(item.status));
  return [heading('Coach verification'),issuedCode ? codeReceipt(issuedCode) : null,
    div('grid admin-grid',
      el('section',{class:'card'},el('h2',{},'Issue a verification code'),
        el('p',{class:'muted'},'Confirm the coach’s role and affiliation with the school before issuing a code. A new code replaces any active code for that email.'),
        form(data => send('issue-coach-code',data,'Verification code created.',({code}) => {
          issuedCode = {code,email:data.email.trim().toLowerCase()};
          render();
          document.querySelector('.issued-code input')?.focus();
        }),field('Coach email',email),field('School',school),
        div('fields',field('Division',input('level','',{required:true,maxlength:100,list:'coach-divisions'})),
          el('datalist',{id:'coach-divisions'},state.levels.map(value => el('option',{value}))),
          field('Starting competition category',select('category',state.categories)),
          field('Conference',input('conference','',{required:true,maxlength:100})),
          field('Region',input('region','',{required:true,maxlength:100}))),
        submit('Generate code'))),
      el('section',{class:'card'},el('h2',{},'Coach requests'),
        pending.length ? el('ul',{class:'admin-list'},pending.map(requestCard))
          : el('p',{class:'muted'},'No pending requests.'),
        handled.length ? el('details',{class:'section'},el('summary',{},'Handled requests'),
          el('ul',{class:'admin-list'},handled.map(requestCard))) : null)),
    el('section',{class:'card section'},el('h2',{},'Issued codes'),
      account.codes.length ? el('ul',{class:'admin-list'},account.codes.map(item => el('li',{},
        el('div',{class:'section-title'},el('strong',{},item.email),badge(item.status)),
        el('p',{},[item.school,item.level,item.conference,item.region].join(' · ')),
        el('p',{class:'muted'},'Issued ',dateTime(item.created),' · Expires ',dateTime(item.expires)),
        item.status === 'Active' ? button('Revoke code',() =>
          send('revoke-coach-code',{id:item.id},'Code revoked.',() => {
            if (issuedCode?.email === item.email) issuedCode = undefined;
          })) : null))) : el('p',{class:'muted'},'No codes issued yet.'))];
}
function formatDecimal(value, places) {
  if (value == null || value === '') return '';
  const [whole, fraction = ''] = String(value).split('.');
  return whole + '.' + fraction.padEnd(places,'0');
}

function formatGpa(value) {
  return formatDecimal(value, Number.isInteger(value) ? 1 : 2);
}

const fallSeason = year => 'Fall ' + year;

function eventEditor(title, entries, seasonal) {
  const rows = div('event-rows');
  function add(event, value, season) {
    const choice = select('event',Object.keys(state.events),event);
    choice.setAttribute('aria-label','Event');
    const trackSeason = seasonal && el('select',{name:'track_season',required:true,'aria-label':'Season'},
      season === 'unassigned' ? el('option',{value:'unassigned'},'Season unassigned')
        : el('option',{value:'',disabled:true},'Select a season'),
      Object.entries(trackSeasons).map(([key,label]) => el('option',{value:key},label)));
    if (trackSeason) trackSeason.value = season ?? '';
    const unit = el('span',{},'');
    const update = () => {unit.textContent = state.events[choice.value] === 'seconds'
      ? 'Seconds or mm:ss' : state.events[choice.value];};
    choice.addEventListener('change',update);
    update();
    const row = div(seasonal ? 'row track-event-row' : 'row',field('Event',choice),
      trackSeason ? field('Season',trackSeason) : null,
      field(unit,input('mark',state.events[event] === 'seconds' ? formatDecimal(value,2) : value,{required:true})),
      button('Remove',() => row.remove()));
    rows.append(row);
    return choice;
  }
  Object.entries(seasonal ?? {}).forEach(([season,marks]) => {
    Object.entries(marks).forEach(([event,value]) => add(event,value,season));
  });
  Object.entries(entries).forEach(([event,value]) => add(event,value,'unassigned'));
  return el('fieldset',{},el('legend',{},title),
    seasonal ? el('p',{class:'muted'},'Add an indoor and an outdoor PR for the same event. Assign a season to older PRs to use them for Scoring. ',link('Add dated results','#results')) : null,
    rows,button('Add event',() => add(undefined,'').focus()));
}
function eventValues(target, bySeason = false) {
  const marks = {}, seasonal_marks = {};
  for (const row of target.querySelectorAll('.event-rows .row')) {
    const key = row.querySelector('[name=event]').value;
    const season = row.querySelector('[name=track_season]')?.value;
    const entries = trackSeasons[season] ? (seasonal_marks[season] ??= {}) : marks;
    if (key in entries) throw new Error(bySeason ? 'Enter one mark per event for each season.' : 'Enter only one mark per event.');
    entries[key] = row.querySelector('[name=mark]').value;
  }
  return bySeason ? {marks,seasonal_marks} : marks;
}
function coachSearchSharing(profile) {
  return el('fieldset',{},el('legend',{},'Coach search'),
    el('p',{class:'muted'},'When listed, coaches who recruit your category can see your display name, category, and the details you select here. Programs you apply to receive your full recruiting profile.'),
    el('label',{class:'check block'},input('discover','yes',{type:'checkbox',checked:profile.discover}),'List me in coach search'),
    div('fields',Object.entries(labels).filter(([key]) => key !== 'athletic').map(([key,label]) =>
      el('label',{class:'check'},input('search_visible',key,{type:'checkbox',checked:profile.search_visible.includes(key)}),label))),
    el('p',{class:'muted section'},'Sharing GPA also shares eligibility with coaches who use that view. Sharing event marks also shares event groups and any available Scoring result. Sharing your Program recruit score requires sharing the marks or academic index the program uses.'));
}

function headshotImage(src, alt) {
  return el('img',{class:'profile-headshot',src,alt,width:104,height:104});
}

async function openPhoto(file) {
  if (!['image/jpeg','image/png','image/webp'].includes(file.type) || file.size > 10 * 1024 * 1024) {
    throw new Error('Choose a JPG, PNG, or WebP image up to 10 MB.');
  }
  try {
    return await createImageBitmap(file);
  } catch {
    throw new Error('This image could not be opened. Try another photo.');
  }
}

function encodeBytes(source) {
  let bytes = '';
  for (let offset = 0; offset < source.length; offset += 8192) {
    bytes += String.fromCharCode(...source.subarray(offset,offset+8192));
  }
  return btoa(bytes);
}

async function renderHeadshot(file) {
  const size = state.headshot_size;
  const canvas = el('canvas',{class:'profile-headshot',width:size,height:size,role:'img','aria-label':'Headshot preview'});
  const photo = await openPhoto(file);
  const crop = Math.min(photo.width,photo.height);
  const context = canvas.getContext('2d');
  context.drawImage(photo,(photo.width-crop)/2,(photo.height-crop)/2,crop,crop,0,0,size,size);
  photo.close();
  return {canvas,data:encodeBytes(context.getImageData(0,0,size,size).data)};
}

async function renderActionPhoto(file) {
  const {edge,min_edge,bytes} = state.action_photo;
  const photo = await openPhoto(file);
  const scale = Math.min(1,edge / Math.max(photo.width,photo.height));
  const width = Math.round(photo.width*scale), height = Math.round(photo.height*scale);
  if (Math.max(photo.width,photo.height) < 800 || Math.min(width,height) < min_edge) {
    photo.close();
    throw new Error('Choose a larger photo, at least 800 pixels on its longest side.');
  }
  const canvas = el('canvas',{class:'action-photo-preview',width,height,role:'img','aria-label':'Action photo preview'});
  const context = canvas.getContext('2d');
  // JPEG has no transparency, so transparent areas become dark like the header.
  context.fillStyle = '#0b1d2a';
  context.fillRect(0,0,width,height);
  context.drawImage(photo,0,0,width,height);
  photo.close();
  for (const quality of [.86,.72,.55]) {
    const blob = await new Promise(resolve => canvas.toBlob(resolve,'image/jpeg',quality));
    if (blob && blob.size <= bytes) return {canvas,data:encodeBytes(new Uint8Array(await blob.arrayBuffer()))};
  }
  throw new Error('This photo is too detailed to save. Try another photo.');
}

// Returns undefined from value() until the athlete changes the photo, and null once they remove it.
function photoPicker({label,hint,saved,savedImage,openLabel,render:draw}) {
  const file = el('input',{type:'file',accept:'image/jpeg,image/png,image/webp'});
  const preview = div('headshot-preview',saved ? [savedImage,
    link(openLabel,saved,{target:'_blank',rel:'noopener noreferrer'})] : null);
  let data, processing = false;
  const remove = button('Remove ' + label.toLowerCase(),() => {
    data = null;
    file.value = '';
    preview.replaceChildren();
    remove.hidden = true;
    file.focus();
  },{hidden:!saved});
  file.addEventListener('change',async () => {
    if (!file.files[0]) return;
    say('');
    processing = true;
    remove.disabled = file.disabled = true;
    try {
      const result = await draw(file.files[0]);
      data = result.data;
      preview.replaceChildren(result.canvas);
      remove.hidden = false;
    } catch (error) {
      file.value = '';
      say(error.message,true);
    } finally {
      processing = false;
      remove.disabled = file.disabled = false;
    }
  });
  return {
    element:div('headshot-picker',preview,field(label,file),el('small',{},hint),remove),
    value() {
      if (processing) throw new Error(`Wait for the ${label.toLowerCase()} preview to load.`);
      return data;
    }
  };
}

// The best mark per event, starting with the athlete's main event group.
function topMarks(marks) {
  const best = new Map();
  for (const mark of marks) {
    const current = best.get(mark.event);
    const better = !current || (state.events[mark.event] === 'seconds' ? mark.value < current.value : mark.value > current.value);
    if (better) best.set(mark.event,mark);
  }
  const groups = {};
  for (const event of best.keys()) (groups[eventDiscipline(event)] ??= []).push(event);
  const ranked = Object.keys(groups).sort((a,b) => groups[b].length - groups[a].length);
  return {groups:ranked,marks:ranked.flatMap(group => groups[group].map(event => best.get(event)))};
}

function athleteHero(account) {
  const d = account.data;
  const {groups,marks} = topMarks(profileMarks(d));
  const facts = marks.slice(0,3).map(({event,value,season}) =>
    [displayMark(event,value),event + ' PR' + (trackSeasons[season] ? ', ' + trackSeasons[season].toLowerCase() : '')]);
  if (d.graduation_year != null) facts.push([d.graduation_year,'Graduation year']);
  if (d.gpa != null) facts.push([formatGpa(d.gpa),'GPA']);
  const fallback = '/track-hero.jpg';
  const image = el('img',{class:'hero-photo',src:account.action_photo_url ?? fallback,alt:'',onerror:() => {
    if (!image.src.endsWith(fallback)) image.src = fallback;
  }});
  const name = el('h1',{},d.name);
  // The stylesheet sizes the name from its longest word so it stays inside the panel.
  name.style.setProperty('--longest-word',Math.max(4,...d.name.split(/[\s-]+/).map(word => word.length)));
  if (d.name.length > 26) name.className = 'is-long';
  return el('section',{class:'hero','aria-label':'Your athlete profile'},image,
    div('hero-copy',
      el('p',{class:'hero-label'},groups.slice(0,2).join(' · ') || 'Athlete'),
      name,
      el('p',{class:'hero-detail'},[d.category + '’s track and field','Targeting ' + d.level].join(' · ')),
      button('Edit profile',() => {
        const first = document.querySelector('#profile-form [name=name]');
        first.focus({preventScroll:true});
        document.querySelector('#profile-form').scrollIntoView();
      },{class:'primary'})),
    facts.length ? el('dl',{class:'hero-facts'},facts.map(([value,label]) =>
      div('',el('dt',{},label),el('dd',{},value))))
      : el('p',{class:'hero-facts hero-hint'},'Add your PRs, graduation year, and GPA to fill in this header.'));
}

function athleteProfile(account) {
  const d = account.data;
  const height = d.height_inches;
  const graduationYear = input('graduation_year',d.graduation_year,{type:'number',min:1900,max:9999,
    'aria-describedby':'team-season-preview'});
  const seasonPreview = el('small',{id:'team-season-preview','aria-live':'polite'});
  const updateSeasonPreview = () => {
    const year = graduationYear.valueAsNumber;
    seasonPreview.textContent = graduationYear.validity.valid && Number.isInteger(year)
      ? 'Expected team season · ' + fallSeason(year) : 'Your team season starts in the fall of your graduation year.';
  };
  graduationYear.addEventListener('input',updateSeasonPreview);
  updateSeasonPreview();
  const headshot = photoPicker({label:'Headshot',saved:account.headshot_url,openLabel:'Open public headshot',
    savedImage:account.headshot_url && headshotImage(account.headshot_url,'Your saved headshot'),render:renderHeadshot,
    hint:'Anyone with the link can view your saved headshot. JPG, PNG, or WebP up to 10 MB.'});
  const actionPhoto = photoPicker({label:'Action photo',saved:account.action_photo_url,openLabel:'Open public action photo',
    savedImage:account.action_photo_url && el('img',{class:'action-photo-preview',src:account.action_photo_url,alt:'Your saved action photo'}),
    render:renderActionPhoto,
    hint:'Fills the header of your profile. Programs you apply to can see it, and anyone with the link can view it. Wide photos with you on the right work best. JPG, PNG, or WebP up to 10 MB.'});
  const save = ({height_feet,height_remainder,...data},target) => {
    if (!height_feet && height_remainder) throw new Error('Enter the feet for your height.');
    return send('save',{
      ...data, headshot:headshot.value(), action_photo:actionPhoto.value(), height_inches:height_feet ? Number(height_feet)*12 + Number(height_remainder) : null,
      ...eventValues(target,true), discover:target.discover.checked,
      search_visible:new FormData(target).getAll('search_visible')
    },'Profile saved.');
  };
  return el('section',{class:'card',id:'profile-form'},
    el('h2',{},'Edit profile'),
    form(save,
    div('fields',field('Display name',input('name',d.name,{required:true,maxlength:80})),
      field('Competition category',select('category',state.categories,d.category)),
      field('Target division',select('level',state.levels,d.level))),
    eventEditor('Personal records (PRs)',d.marks,d.seasonal_marks ?? {}),
    el('fieldset',{},el('legend',{},'Photos and height (optional)'),
      div('fields',state.action_photo ? actionPhoto.element : null,headshot.element,
        div('fields height-fields',
          field('Height (feet)',input('height_feet',height == null ? '' : Math.floor(height/12),{type:'number',min:2,max:9})),
          field('Height (inches)',input('height_remainder',height == null ? '' : height%12,{type:'number',min:0,max:11}))))),
    div('fields',field('Unweighted GPA (4.0 scale)',input('gpa',formatGpa(d.gpa),{type:'number',min:0,max:4,step:.01})),
      field('SAT (optional)',input('sat',d.sat,{type:'number',min:400,max:1600})),
      field('ACT (optional)',input('act',d.act,{type:'number',min:1,max:36}))),
    el('fieldset',{},el('legend',{},'Recruiting details'),
      div('fields',
        field('High school',input('high_school',d.high_school,{maxlength:120})),
        field('Club team',input('club_team',d.club_team,{maxlength:120})),
        field('Hometown',input('hometown',d.hometown,{maxlength:120})),
        div('',field('Graduation year',graduationYear),seasonPreview))),
    el('fieldset',{},el('legend',{},'Optional recruiting contact'),
      div('fields',field('Email or other contact',input('contact',d.contact,{maxlength:120})),
        field('Phone number',input('phone',d.phone,{type:'tel',maxlength:40})))),
    coachSearchSharing(d),
    submit('Save profile')));
}
function standardsSelector(program) {
  const control = select('category',state.categories,standardsCategory ?? program.category);
  for (const option of control.options) {
    option.textContent = option.value === 'Men' ? 'Men’s' : 'Women’s';
  }
  control.addEventListener('change',() => {standardsCategory = control.value;});
  return control;
}
function recruitingScoreSettings(program) {
  const options = program.recruiting_scores;
  const supportsAcademicDisplay = Object.hasOwn(program,'academic_display');
  const scores = [
    ['athletic','Compares PRs with championship benchmarks.'],
    ['overall','Uses your saved event and academic standards. The recruit score minimum applies while enabled.']
  ];
  const academic = el('select',{name:'academic_display'},
    el('option',{value:'index'},labels.academic),el('option',{value:'eligibility'},'Eligibility'));
  academic.value = program.academic_display;
  return div('card',el('h2',{},'Recruiting scores'),
    el('p',{class:'muted'},'These settings apply to all competition categories in your program.'),
    form(({athletic,overall,academic_display}) => send('save-recruiting-scores',{
      athletic:athletic === 'on', overall:overall === 'on', academic_display
    },'Recruiting score settings saved.'),
    ...scores.map(([key,description]) => el('label',{class:'score-setting'},
      el('span',{class:'score-setting-copy'},el('strong',{id:`score-label-${key}`},labels[key]),
        el('small',{id:`score-description-${key}`,class:'muted'},description)),
      input(key,'on',{type:'checkbox',role:'switch',checked:options[key],
        'aria-labelledby':`score-label-${key}`,'aria-describedby':`score-description-${key}`}))),
    supportsAcademicDisplay ? field('Academic display',academic) : null,
    el('small',{class:'muted'},supportsAcademicDisplay ? 'Eligibility uses an unweighted GPA of 2.3 or higher.'
      : 'Restart TrackSpot and reload this page to change the academic display.'),
    submit('Save score settings')));
}
function standardsSharing(program) {
  return div('card',el('h2',{},'Show standards to athletes'),
    form(({publish}) => send('save-standards-sharing',{publish:publish === 'on'},'Standards sharing saved.'),
      el('label',{class:'score-setting'},el('span',{class:'score-setting-copy'},
        el('strong',{id:'publish-label'},'Publish event cutoffs and academic minimum'),
        el('small',{id:'publish-description',class:'muted'},'Every athlete will see them on your program page and in Find your program. Your recruit score minimum and screening margin stay private.')),
        input('publish','on',{type:'checkbox',role:'switch',checked:program.publish_standards === true,
          'aria-labelledby':'publish-label','aria-describedby':'publish-description'})),
      submit('Save sharing')));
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
// Status tags carry an icon as well as a color.
const statusTags = {'Meets standards':['good','✓'],'Not currently viable':['low','✕'],'Needs review':['action','!'],
  'Offered':['action','!'],'Offer accepted':['good','✓']};
function badge(text, discipline) {
  const [style,icon] = statusTags[text] ?? [];
  return el('span',{class:'tag' + (style ? ' ' + style : ''),'data-discipline':discipline},
    icon ? el('span',{'aria-hidden':'true'},icon) : null,text);
}
const disciplineBadge = discipline => badge(discipline, discipline);
const eventDiscipline = event => Object.keys(state.disciplines).find(
  discipline => state.disciplines[discipline].includes(event));
const eventBadge = (event, value, season) => badge(
  [event,trackSeasons[season] ?? 'Season unassigned',displayMark(event,value)].join(' · '),eventDiscipline(event));

function profileMarks(details = {}) {
  const marks = Object.entries(details.marks ?? {}).map(([event,value]) => ({event,value}));
  for (const [season,entries] of Object.entries(details.seasonal_marks ?? {})) {
    marks.push(...Object.entries(entries).map(([event,value]) => ({event,value,season})));
  }
  return marks;
}

function eventBadges(details) {
  return profileMarks(details).map(({event,value,season}) => eventBadge(event,value,season));
}

const academicKey = program => program.academic_display === 'eligibility' ? 'eligible' : 'academic';

function eligibilityIndicator(eligible) {
  if (eligible == null) return el('span',{class:'muted'},'Unknown');
  return el('span',{class:'eligibility-icon ' + (eligible ? 'is-eligible' : 'is-ineligible'),
    role:'img','aria-label':eligible ? 'Yes' : 'No'},eligible ? '✓' : '✕');
}

function metrics(item) {
  const parts = [
    ...(item.disciplines || []).map(disciplineBadge),
    ...Object.entries(item.scores || {}).filter(([key]) => labels[key]).map(([key,value]) =>
      badge(labels[key] + ' ' + (value == null ? 'unavailable' : value + '/100'))),
    Object.hasOwn(item.scores,'eligible') ? el('span',{class:'tag'},'Eligible ',eligibilityIndicator(item.scores.eligible)) : null,
    ...eventBadges(item.details)
  ];
  for (const [key,value] of Object.entries(item.details || {})) {
    if (key !== 'marks' && labels[key] && value != null && value !== '') {
      parts.push(el('p',{class:'detail'},labels[key] + ' · ' + profileValue(key,value)));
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

function profileValue(key, value) {
  if (key === 'gpa') return formatGpa(value);
  if (key === 'height_inches') return `${Math.floor(value/12)}′ ${value%12}″`;
  return value;
}

function profileFacts(details, fields) {
  return Object.entries(fields).flatMap(([key,label]) => {
    const value = details[key];
    return value == null || value === '' ? [] : [div('profile-fact',el('dt',{},label),
      el('dd',{},profileValue(key,value)))];
  });
}

function profileScore(key, score) {
  return div('profile-score ' + key,el('span',{},key === 'eligible' ? 'Eligible' : labels[key]),
    el('strong',{},key === 'eligible' ? eligibilityIndicator(score) : (score ?? '—')));
}

function benchmarkDetails(fit) {
  const unit = state.events[fit.event];
  const suffix = {seconds:'s',meters:'m',points:'pts'}[unit];
  const difference = gap => {
    if (gap === 0) return 'matches the benchmark';
    const direction = unit === 'seconds' ? (gap < 0 ? 'faster' : 'slower') : (gap < 0 ? 'above' : 'below');
    const magnitude = Math.round(Math.abs(gap) * 10000) / 10000;
    return `${magnitude ? formatDecimal(magnitude,2) : '<0.0001'} ${suffix} ${direction}`;
  };
  const tiers = fit.benchmarks.map(({tier,mark,seasons,gap,weight}) => {
    const label = benchmarkTiers[tier];
    const annual = seasons.map(({year,mark,time_qualifier,source}) => el('li',{},
      link(String(year),source,{target:'_blank',rel:'noopener noreferrer','aria-label':`${year} ${label} results`}),
      el('span',{},displayMark(fit.event,mark)),
      time_qualifier != null ? el('small',{},`Last time qualifier ${displayMark(fit.event,time_qualifier)}`) : null));
    return el('li',{},el('strong',{},`${label} · ${displayMark(fit.event,mark)}`),
      el('small',{},`${difference(gap)} · ${seasons.length} seasons · ${weight}% weight`),
      el('details',{},el('summary',{},'Annual qualifying marks'),el('ul',{class:'benchmark-seasons'},annual)));
  });
  return div('benchmark-details',
    el('p',{},el('strong',{},`${trackSeasons[fit.season]} ${fit.event}`),` · PR ${displayMark(fit.event,fit.mark)}`),
    el('ul',{},tiers));
}

function coachProfile(account, source, id) {
  const submitted = account.submissions.find(item => item.id === id);
  const applicationView = source !== 'search';
  const item = applicationView ? submitted : account.athletes.find(athlete => athlete.id === id);
  const back = link(source === 'search' ? 'Back to athlete search' : source === 'team' ? 'Back to My Team' : 'Back to submissions',
    '#' + source,{class:'profile-back'});
  if (!item) return [back,heading('Athlete profile'),div('card',el('h2',{},'Profile unavailable'))];

  const academic = academicKey(account.data);
  const seasons = account.roster[id] ?? [];
  const season = (source === 'team' ? seasons[0] : item.season) ?? seasons[0];
  const accepted = item.accepted_season != null;
  const onRoster = accepted && seasons.includes(item.accepted_season);
  const contacts = profileFacts(item.details,{contact:'Email or other contact',phone:'Phone number'});
  const background = profileFacts(item.details,{
    high_school:'High school',club_team:'Club team',hometown:'Hometown',graduation_year:'Graduation year',
    target_division:'Target division',height_inches:labels.height_inches,gpa:labels.gpa,sat:labels.sat,act:labels.act,
  });
  const marks = eventBadges(item.details);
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
  const photo = item.action_photo_url
    ? el('img',{class:'recruit-photo',src:item.action_photo_url,alt:item.name + ' competing',onerror:() => photo.remove()}) : null;
  return [back,div('card recruit-header' + (photo ? ' has-photo' : ''),photo,
      item.headshot_url ? headshotImage(item.headshot_url,item.name + ' headshot') : null,
      div('profile-identity',el('h1',{},item.name),
        div('profile-tags',badge(item.category),item.disciplines.map(disciplineBadge))),
      applicationView ? div('profile-meta',
        div('profile-season',el('small',{},'Team season'),el('strong',{},season == null ? '—' : fallSeason(season))),
        item.needs_review ? reviewIndicator() : null,
        link('Timeline','#timeline/' + id)) : null),
    progressionSection(id),
    div('card recruit-profile',
    div('profile-summary',profileScore(academic,item.scores[academic]),
      account.data.recruiting_scores.athletic ? profileScore('athletic',item.scores.athletic) : null,toggle),
    item.athletic_fit ? benchmarkDetails(item.athletic_fit) : null,
    Object.hasOwn(item.scores,'athletic') && item.scores.athletic == null
      ? el('p',{class:'muted'},'Insufficient benchmark data for shared, season-labeled PRs.') : null,
    moreInfo,
    el('section',{class:'profile-contact','aria-labelledby':'profile-contact-heading'},
      el('h3',{id:'profile-contact-heading'},'Contact Info'),
      contacts.length ? el('dl',{class:'profile-facts'},contacts) : el('p',{class:'muted'},'No contact information shared.')),
    applicationView ? div('profile-actions',reviewForm(item),
      accepted && !onRoster ? button('Add to My Team',() => send('roster-add',{id},'Added to My Team.'),{class:'primary'}) : null,
      onRoster ? el('p',{class:'muted'},'On your ' + fallSeason(item.accepted_season) + ' roster') : null)
      : submitted ? link('View submitted application','#athlete/submissions/' + id) : null)];
}

function affiliationTags(program) {
  return [program.level,program.conference,program.region].filter(Boolean).map(value => badge(value));
}

function programPageEditor(program) {
  const page = program.page ?? {};
  const description = el('textarea',{name:'description',maxlength:3000,rows:6},page.description ?? '');
  return div('card',el('h2',{},program.name),div('block',affiliationTags(program)),
    el('p',{class:'muted'},'Athletes can see these details on your program page. Contact the administrator for changes to your verified affiliation.'),
    form(data => send('save-program-page',data,'Program page saved.'),
      field('Location',input('location',page.location,{maxlength:120})),
      field('About the program',description),
      field('Official website',input('website',page.website,{type:'url',maxlength:300,placeholder:'https://'})),
      submit('Save program page')));
}

function confirmApplication(program, existing = false) {
  if (!state.full_application_sharing) {
    say('Restart TrackSpot to enable full application sharing, then reload this page.',true);
    return;
  }
  const label = existing ? 'Share full profile' : 'Submit application';
  const dialog = el('dialog',{class:'application-dialog','aria-labelledby':'application-title','aria-describedby':'application-disclosure'},
    el('h2',{id:'application-title'},existing ? 'Update application to ' + program.name : 'Apply to ' + program.name),
    el('div',{id:'application-disclosure'},
      el('p',{},'The coaches at ',el('strong',{},program.name),' will see your full recruiting profile, including your PRs, grades and test scores, dated results, headshot, action photo, height, school and recruiting details, and any contact information you entered.'),
      el('p',{},'Updates you save to your profile will also be visible to this program while your application is active. You can withdraw it from Submissions.')),
    el('form',{method:'dialog',class:'actions section'},
      el('button',{type:'submit',value:'cancel',autofocus:true},'Cancel'),
      el('button',{type:'submit',value:'confirm',class:'primary'},label)));
  dialog.addEventListener('close',() => {
    dialog.remove();
    if (dialog.returnValue === 'confirm') {
      send(existing ? 'confirm-application-sharing' : 'submit',{id:program.id,confirm_full_profile:true},
        existing ? 'Full profile shared.' : 'Application submitted.');
    }
  });
  document.body.append(dialog);
  dialog.showModal();
}

function submitToProgram(account, program) {
  const sent = account.submissions.some(entry => entry.id === program.id);
  return button(sent ? 'Submitted' : 'Submit application',() => confirmApplication(program),{class:'primary',disabled:sent});
}

function postedStandards(account, {events,academic}) {
  const items = [...Object.entries(events).map(([event,value]) => div('standard',badge(event,eventDiscipline(event)),el('strong',{},displayMark(event,value)))),
    academic == null ? null : div('standard',badge('Academic index minimum'),el('strong',{},academic))].filter(Boolean);
  return div('card',el('h2',{},'Posted standards'),items.length ? div('standard-grid',items)
    : el('p',{class:'muted'},`No standards posted for ${account.data.category}’s events.`));
}

function collegeProfile(account, id) {
  const program = account.programs.find(item => item.id === id);
  const back = link('Back to programs','#programs');
  if (!program) return [back,heading('Program unavailable')];
  return [back,heading(program.name,program.location),
    div('card',div('block',affiliationTags(program)),el('h2',{},'About the program'),
      el('p',{class:'program-description'},program.description || 'This program hasn’t posted a description yet.'),
      program.website ? link('Official website',program.website,{target:'_blank',rel:'noopener noreferrer'}) : null,
      div('section',submitToProgram(account,program))),
    program.standards ? postedStandards(account,program.standards) : null,
    Object.hasOwn(program,'athletic_fit') ? div('card',el('h2',{},labels.athletic),
      program.athletic_fit ? div('',el('strong',{class:'score'},program.athletic_fit.score + '/100'),
        benchmarkDetails(program.athletic_fit))
        : el('p',{class:'muted'},'Insufficient benchmark data for your indoor or outdoor PRs. ',link('Edit PRs','#profile'))) : null];
}

function directory(account, coach) {
  const query = input('search','',{type:'search',placeholder:coach ? 'Name, event, or discipline' : 'School, division, conference, or region'});
  const results = div('results');
  function update() {
    const term = query.value.trim().toLowerCase();
    const items = (coach ? account.athletes : account.programs).filter(item =>
      [item.name,item.level,item.category,item.location,item.conference,item.region,
        ...profileMarks(item.details).map(({event}) => event),...(item.disciplines || [])]
        .some(value => value?.toLowerCase().includes(term)));
    if (coach && account.data.recruiting_scores.overall) {
      sortByScore(items,'overall',account.data.recruiting_scores.athletic);
    }
    results.replaceChildren(...items.map(item => {
      if (coach) return div('card',el('h3',{},profileLink(item,'search')),metrics(item));
      return div('card',el('h3',{},link(item.name,'#program/' + item.id)),affiliationTags(item),
        item.athletic_fit ? badge(labels.athletic + ' ' + item.athletic_fit.score + '/100') : null,
        item.location ? el('p',{class:'muted'},item.location) : null,
        div('section',submitToProgram(account,item)));
    }));
    if (!items.length) results.append(emptyState(term ? 'No matching results' : coach ? 'No athletes listed yet' : 'No programs yet',
      term ? 'Try a shorter or different search.' : coach ? 'Athletes who opt in to coach search will appear here.' : 'Programs appear here once their coaches are verified.'));
  }
  query.addEventListener('input',update);
  update();
  return [field(coach ? 'Search athletes' : 'Search programs',query),results];
}
function displayMark(event, value) {
  if (state.events[event] === 'seconds' && value >= 60) {
    const tenThousandths = Math.round(value * 10000);
    const remainder = (tenThousandths % 600000) / 10000;
    const display = formatDecimal(remainder,2);
    return Math.floor(tenThousandths / 600000) + ':' + (remainder < 10 ? '0' : '') + display;
  }
  return state.events[event] === 'meters' ? value + ' m' : state.events[event] === 'points' ? value + ' pts' : formatDecimal(value,2) + ' s';
}

// Each filter supplies both the number on a coach home card and the list it opens.
const applicantFilters = {
  'meets-standards':{label:'Meets standards',test:item => item.status === 'Meets standards'},
  'needs-review':{label:'To review',test:item => item.needs_review},
  accepted:{label:'Accepted, not on roster',test:(item,account) =>
    item.accepted_season != null && !account.roster[item.id]?.includes(item.accepted_season)}
};
const filterApplicants = (account, key) => account.submissions.filter(item => applicantFilters[key].test(item,account));

function progressRing(value, total, caption) {
  const radius = 42, length = 2 * Math.PI * radius;
  const share = total ? Math.min(1,value / total) : 0;
  const ring = svg('svg',{class:'ring',viewBox:'0 0 100 100','aria-hidden':'true'},
    svg('circle',{class:'ring-track',cx:50,cy:50,r:radius}));
  if (share) ring.append(svg('circle',{class:'ring-value',cx:50,cy:50,r:radius,
    'stroke-dasharray':`${share * length} ${length}`,transform:'rotate(-90 50 50)'}));
  return div('ring-wrap',ring,div('ring-text',el('strong',{},Math.round(100 * value / total) + '%'),el('small',{},caption)));
}

// Tones: met (good news), action (needs a reply), info (status only), clear (nothing waiting).
function alertCard({tone,label,value,title,text,href,action,art,extra}) {
  return el('article',{class:'alert-card tone-' + tone},
    div('alert-body',div('alert-copy',el('p',{class:'alert-label'},label),
      el('h2',{},el('span',{class:'alert-value'},value),' ' + title),el('p',{class:'alert-text'},text),extra),art),
    el('a',{class:'alert-footer',href},action,icon('arrow')));
}

function rosterCard(account) {
  const target = account.data.roster_target;
  const count = Object.values(account.roster).filter(seasons => seasons.includes(currentYear)).length;
  const targetInput = input('target',target,{type:'number',min:1,max:500,inputmode:'numeric'});
  const editor = form(data => send('save-roster-target',data,'Roster target saved.'),
    field('Roster target',targetInput),submit('Save target'));
  editor.className = 'target-form';
  editor.hidden = true;
  const toggle = button(target ? 'Edit target' : 'Set a roster target',() => {
    editor.hidden = !editor.hidden;
    toggle.setAttribute('aria-expanded',String(!editor.hidden));
    if (!editor.hidden) targetInput.focus();
  },{class:'text-button','aria-expanded':'false'});
  const open = target - count;
  return alertCard({tone:'info',label:`${currentYear} roster`,value:target ? `${count} of ${target}` : count,
    title:target ? 'roster spots filled' : count === 1 ? 'athlete on your roster' : 'athletes on your roster',
    text:!target ? 'Set a target to track how many spots are left.' : open > 0 ? `${plural(open,'spot')} still open.`
      : open === 0 ? 'Your roster is full.' : `${plural(-open,'athlete')} over your target.`,
    href:'#team',action:'View My Team',extra:[toggle,editor],
    art:target ? progressRing(count,target,'filled') : div('alert-icon',icon('person'))});
}

function coachDashboard(account) {
  const program = account.data;
  const applicants = account.submissions.length;
  const [meets,review,accepted] = Object.keys(applicantFilters).map(key => filterApplicants(account,key).length);
  const visits = account.visits_waiting ?? 0;
  const symbol = name => div('alert-icon',icon(name));
  const cards = [
    alertCard({tone:meets ? 'met' : 'clear',label:'Your standards',value:plural(meets,'recruit'),
      title:meets === 1 ? 'hits your standard' : 'hit your standard',
      text:applicants ? `Out of ${plural(applicants,'applicant')}, using your event and academic standards.` : 'Applicants who qualify will appear here.',
      href:'#submissions/meets-standards',action:'View matching recruits',
      art:meets ? progressRing(meets,applicants,'of applicants') : symbol('check')}),
    alertCard({tone:review ? 'action' : 'clear',label:'Applications',value:plural(review,'application'),title:'to review',
      text:review ? 'New, or changed since you last set a status.' : 'You’re caught up on new and updated applications.',
      href:'#submissions/needs-review',action:review ? 'Review applications' : 'View applications',art:symbol(review ? 'inbox' : 'check')}),
    alertCard({tone:accepted ? 'action' : 'clear',label:'Offers',value:plural(accepted,'accepted offer'),title:'to add',
      text:accepted ? 'These athletes said yes and aren’t on your roster yet.' : 'No accepted offers are waiting for a roster spot.',
      href:'#submissions/accepted',action:accepted ? 'Add to your roster' : 'View accepted offers',art:symbol(accepted ? 'person' : 'check')}),
    alertCard({tone:visits ? 'action' : 'clear',label:'Visits',value:plural(visits,'visit'),title:'to confirm',
      text:visits ? 'Athletes proposed dates and are waiting for your reply.' : 'No visit requests are waiting for a reply.',
      href:'#timeline/visits',action:visits ? 'Reply to requests' : 'View visits',art:symbol(visits ? 'calendar' : 'check')}),
    rosterCard(account)
  ];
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
    el('section',{class:'coach-deck'},
      heading('Hello, ' + program.name, ['Verified coach',program.level,program.conference,program.region].filter(Boolean).join(' · ')),
      div('alert-grid',cards)),
    div('standards card',
      div('section-title',el('h2',{},'Your declared standards'),link('Edit standards','#standards')),
      field('Competition category',category),
      contents),
    div('quick-links',
      link('Submissions · ' + applicants,'#submissions'),
      link('My Team · ' + Object.keys(account.roster).length,'#team'),
      link('Find athletes','#search'))
  ];
}

function fitGauge(key, label, score) {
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

function sortByScore(items, key, breakTiesWithScoring = false) {
  const incomplete = breakTiesWithScoring && key === 'overall'
    ? new Set(items.filter(item => item.scores.athletic == null).map(item => item.scores.overall)) : null;
  items.sort((a,b) => {
    const difference = (b.scores[key] ?? -1) - (a.scores[key] ?? -1);
    if (difference || !incomplete || a.scores.overall == null || incomplete.has(a.scores.overall)) return difference;
    return b.scores.athletic - a.scores.athletic;
  });
}

function coachList(account, team, view) {
  const items = team ? account.submissions.filter(item => account.roster[item.id]) : account.submissions;
  const yearFor = item => Number(item.created.slice(0,4));
  const disciplines = [...new Set(items.flatMap(item => item.disciplines))].sort();
  const seasons = [...new Set([currentYear, ...(team ? Object.values(account.roster).flat() : items.map(yearFor))])]
    .sort((a,b) => b-a);
  // Cards count every season, so their lists open on every season too.
  const year = select('season',team ? seasons : ['All seasons',...seasons],team ? currentYear : view ? 'All seasons' : seasons[0]);
  const show = el('select',{name:'show'},el('option',{value:''},'All applicants'),
    Object.entries(applicantFilters).map(([value,{label}]) => el('option',{value},label)));
  show.value = view ?? '';
  const filter = select('discipline',['All disciplines',...disciplines]);
  const options = account.data.recruiting_scores;
  const academic = academicKey(account.data);
  const scoreSorts = {[academic === 'eligible' ? 'Eligible first' : 'Highest academic index']:academic};
  if (options.athletic) scoreSorts['Highest Scoring'] = 'athletic';
  if (options.overall) scoreSorts['Highest Program recruit score'] = 'overall';
  const sort = select('sort',team ? ['Name A–Z','Name Z–A'] :
    ['Most recent','Name A–Z',...Object.keys(scoreSorts)]);
  const list = el('ul',{class:'recruit-list'});
  const count = el('p',{class:'list-count muted',role:'status'});
  function update() {
    const season = Number(year.value);
    const visible = items.filter(item =>
      (team ? account.roster[item.id]?.includes(season) : year.value === 'All seasons' || yearFor(item) === season) &&
      (team || !show.value || applicantFilters[show.value].test(item,account)) &&
      (filter.value === 'All disciplines' || item.disciplines.includes(filter.value)));
    if (sort.value.startsWith('Name')) {
      visible.sort((a,b) => a.name.localeCompare(b.name) * (sort.value === 'Name A–Z' ? 1 : -1));
    } else if (scoreSorts[sort.value]) {
      sortByScore(visible,scoreSorts[sort.value],options.athletic);
    }
    list.replaceChildren(...visible.map(item => {
      const marks = eventBadges(item.details);
      return el('li',{class:team ? 'recruit-row' : 'recruit-row applicant-row'},
        div('recruit-name',!team && item.needs_review ? reviewIndicator() : null,
          profileLink(item,team ? 'team' : 'submissions')),
        div('disciplines',item.disciplines.length ? item.disciplines.map(disciplineBadge) : badge('Unlisted')),
        team ? div('recruit-marks',marks.length ? marks : el('small',{},'No shared marks'))
             : div('recruit-scores',
               options.athletic ? fitGauge('athletic',labels.athletic,item.scores.athletic) : null,
               options.overall ? fitGauge('overall',labels.overall,item.scores.overall) : null,
               academic === 'eligible' ? div('recruit-score eligible',
                 el('strong',{class:'eligibility-reading'},eligibilityIndicator(item.scores.eligible)),el('small',{},'Eligible'))
                 : fitGauge('academic',labels.academic,item.scores.academic)),
        team ? button('Remove',() => {
          if (window.confirm('Remove ' + item.name + ' from the ' + season + ' roster?')) {
            send('roster-remove',{id:item.id,season},'Removed from My Team.');
          }
        },{'aria-label':'Remove ' + item.name + ' from the roster'}) : null);
    }));
    count.textContent = team ? plural(visible.length,'athlete') : plural(visible.length,'applicant');
    if (!visible.length) {
      list.append(el('li',{},emptyState(team ? 'No matching team members' : 'No matching submissions',team
        ? 'Change the season or filter, or open a submission to add an athlete to your team.'
        : 'Change the season or filter to see more applicants.')));
    }
  }
  [year,show,filter,sort].forEach(control => control.addEventListener('change',update));
  update();
  return [
    div('list-header',heading(team ? 'My Team' : 'My Applicants',team ? account.data.name : null),
      div('list-controls',field('Season',year),team ? null : field('Show',show),field('Filter',filter),field('Sort',sort))),
    count,list
  ];
}

function submissions(account) {
  if (!account.submissions.length) return emptyState('No submissions yet','Apply to a program and its review status will appear here.',link('Browse programs','#programs',{class:'primary'}));
  return account.submissions.map(item => div('card',el('h3',{},item.name),
    badge(item.level),badge(item.accepted_season != null ? 'Offer accepted' : item.review),
    !item.coach_verified ? el('p',{class:'muted'},'This program is awaiting coach verification.') : null,
    state.full_application_sharing && !item.full_profile ? el('p',{class:'muted'},'This application uses your earlier sharing settings.') : null,
    item.season == null ? null : el('p',{},(item.accepted_season == null ? 'Expected team season · ' : 'Team season · ') + fallSeason(item.season)),
    div('section actions',link('Timeline','#timeline/' + item.id),
      state.full_application_sharing && !item.full_profile && item.coach_verified
        ? button('Share full profile',() => confirmApplication(item,true)) : null,
      item.coach_verified && item.review === 'Offered' && item.accepted_season == null ? (item.season != null
        ? button('Accept offer for ' + fallSeason(item.season),() => send('accept-offer',{id:item.id},'Offer accepted.'),{class:'primary'})
        : link('Set your graduation year','#profile')) : null,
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
  document.documentElement.dataset.role = account?.role ?? 'public';
  const hash = location.hash;
  const verification = hash.startsWith('#verify-athlete/');
  updateBrand();
  themeToggle.hidden = Boolean(account);
  if (!account || verification) {
    app.classList.remove('has-hero','has-deck','is-finder');
    navigation.replaceChildren(link('About','#about'),
      link('Get help','#support',{'aria-current':hash === '#support' ? 'page' : null}),
      link('Sign up / Sign in','#signin',{class:'primary'}));
    const publicViews = {'#signin':auth,'#signup':athleteSignupPage,'#coach-signup':auth,'#admin-signin':auth,
      '#coach-request':coachRequestPage,'#support':supportPage,'#forgot-password':passwordResetPage};
    const view = verification ? athleteVerificationPage(hash.slice('#verify-athlete/'.length),Boolean(account))
      : Object.hasOwn(publicViews,hash) ? publicViews[hash]() : landing();
    app.replaceChildren(...[view].flat());
    if (hash === '#about') document.querySelector('#about').scrollIntoView();
    return;
  }

  const coach = account.role === 'coach' && !account.needs_verification;
  const athlete = account.role === 'athlete';
  const admin = account.role === 'administrator';
  const route = coach && hash.match(/^#athlete\/(search|submissions|team)\/(\d+)$/);
  const programRoute = athlete && hash.match(/^#program\/(\d+)$/);
  const pages = coach
    ? {dashboard:'Dashboard',submissions:'Submissions',team:'My Team',timeline:'Timeline',search:'Athlete search',standards:'Standards','edit-program':'Edit program page',support:'Support'}
    : athlete ? {profile:'Profile',programs:'Programs',submissions:'Submissions',find:'Find your program',results:'Results',timeline:'Timeline',support:'Support'}
    : admin ? {'admin-codes':'Coach verification','admin-issues':'Technical issues'}
    : {verify:'Verify coach account','coach-request':'Request a code',support:'Support'};
  const [section,...rest] = hash.slice(1).split('/');
  const view = {submissions:key => coach && Object.hasOwn(applicantFilters,key),
    timeline:key => /^\d+$/.test(key) || (coach && key === 'visits')}[section]?.(rest.join('/')) ? rest[0] : null;
  const requested = route ? route[1] : programRoute ? 'programs' : view || !rest.length ? section : '';
  const page = Object.hasOwn(pages,requested) ? requested : Object.keys(pages)[0];
  const waiting = account.visits_waiting ? el('span',{class:'nav-count'},account.visits_waiting,
    el('span',{class:'visually-hidden'},account.visits_waiting === 1 ? ' visit to confirm' : ' visits to confirm')) : null;
  const navLink = ([key,title], cls) => link([title,key === 'timeline' && waiting ? waiting.cloneNode(true) : null].filter(Boolean),
    '#' + key,{class:cls,'aria-current':page === key ? 'page' : null});
  const entries = Object.entries(pages);
  const mainCount = coach || athlete ? 3 : admin ? entries.length : 1;
  const wideCount = coach ? 4 : athlete ? 6 : mainCount;
  navigation.replaceChildren(...entries.slice(0,wideCount).map((entry,index) => navLink(entry,index < mainCount ? null : 'nav-wide')),
    el('details',{class:'account-menu'},
      el('summary',{'aria-label':'Account menu'},el('span',{class:'avatar','aria-hidden':'true'},account.data.name.trim()[0]?.toUpperCase() || '•')),
      div('account-dropdown',el('strong',{},account.data.name),
        entries.slice(mainCount).map((entry,index) => navLink(entry,mainCount + index < wideCount ? 'nav-narrow' : null)),
        el('div',{class:'theme-options',role:'group','aria-label':'Appearance'},
          [['light','Light mode'],['dark','Dark mode']].map(([value,label]) =>
            el('button',{type:'button','data-theme-choice':value,
              'aria-pressed':String(document.documentElement.dataset.theme === value)},label))),
        button('Sign out',() => send('logout',{},'Signed out.')))));
  const content = {
    dashboard:() => coachDashboard(account),
    'edit-program':() => [heading('Edit program page'),programPageEditor(account.data)],
    standards:() => [heading('Standards'),recruitingScoreSettings(account.data),coachStandards(account.data),standardsSharing(account.data)],
    submissions:() => coach ? coachList(account,false,view) : [heading('Submissions'),submissions(account)],
    team:() => coachList(account,true),
    search:() => [heading('Athlete search'),directory(account,true)],
    profile:() => [athleteHero(account),athleteProfile(account)],
    programs:() => [div('list-header',heading('Programs'),link('Find your program','#find',{class:'primary'})),directory(account,false)],
    timeline:() => timelinePage(account,view),
    results:() => resultsPage(account),
    find:() => finderPage(account),
    verify:() => verifyCoachPage(account),
    'coach-request':() => coachRequestPage(account),
    support:() => supportPage(account),
    'admin-codes':() => administratorCodes(account),
    'admin-issues':() => administratorIssues(account),
  };
  const contents = route ? coachProfile(account,route[1],Number(route[2]))
    : programRoute ? collegeProfile(account,Number(programRoute[1])) : content[page]();
  app.classList.toggle('has-hero',athlete && page === 'profile');
  app.classList.toggle('has-deck',coach && page === 'dashboard');
  app.classList.toggle('is-finder',athlete && page === 'find');
  app.replaceChildren(...[contents].flat(3).filter(element => element != null));
}
function refresh() {
  load().catch(error => {
    app.setAttribute('aria-busy','false');
    if (state) say(error.message,true);
    else app.replaceChildren(errorState('TrackSpot couldn’t load','Check that the server is running, then try again.',() => {
      app.setAttribute('aria-busy','true');
      app.replaceChildren(loadingState('Loading TrackSpot…'));
      refresh();
    }));
  });
}
window.addEventListener('hashchange',() => {
  say('');
  const hash = location.hash;
  const submissionsView = hash === '' || /^#(dashboard|submissions|team|athlete\/(submissions|team)\/)/.test(hash);
  if (!state || state.account?.role === 'administrator' || hash === '#support'
      || (state.account?.role === 'coach' && submissionsView)) refresh();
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
