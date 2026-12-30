'use strict';

// Kept between visits so the page redraws at once. app.js clears it when the account signs out.
let timelineCache = {threads:null,details:{},scroll:0,visitsOnly:false};
const resetTimeline = () => { timelineCache = {threads:null,details:{},scroll:0,visitsOnly:false}; };
const contactKinds = {call:'Call',message:'Message',meet:'Meet',visit:'Visit',application:'Application'};

function shiftedDay(days) {
  const day = localDay(today());
  day.setDate(day.getDate() + days);
  return [day.getFullYear(),day.getMonth() + 1,day.getDate()].map(part => String(part).padStart(2,'0')).join('-');
}

function dateGroup(date) {
  const now = today();
  if (date > now) return 'Upcoming';
  if (date === now) return 'Today';
  if (date >= shiftedDay(-7)) return 'Last 7 days';
  return date >= shiftedDay(-30) ? 'Last 30 days' : 'Earlier';
}

function threadList(threads, selected, coach) {
  const list = div('thread-groups');
  const search = input('thread-search','',{type:'search',placeholder:coach ? 'Find a recruit' : 'Find a program',
    'aria-label':coach ? 'Find a recruit' : 'Find a program'});
  const waiting = threads.filter(thread => thread.visit_waiting);
  function update() {
    const term = search.value.trim().toLowerCase();
    const visible = (timelineCache.visitsOnly ? waiting : threads).filter(thread => thread.name.toLowerCase().includes(term));
    const groups = Object.groupBy ? Object.groupBy(visible,thread => dateGroup(thread.last.date))
      : visible.reduce((all,thread) => { (all[dateGroup(thread.last.date)] ??= []).push(thread); return all; },{});
    list.replaceChildren(...Object.entries(groups).map(([label,items]) => el('section',{'aria-label':label},el('h3',{},label),
      el('ul',{},items.map(thread => el('li',{},link([icon(thread.last.kind),el('span',{class:'thread-name'},thread.name),
        thread.visit_waiting ? el('span',{class:'tag action'},el('span',{'aria-hidden':'true'},'!'),'Confirm')
          : el('span',{class:'thread-count'},thread.count,el('span',{class:'visually-hidden'},thread.count === 1 ? ' entry' : ' entries'))],
        '#timeline/' + thread.id,{'aria-current':thread.id === selected ? 'page' : null})))))));
    if (!visible.length) list.append(el('p',{class:'muted thread-empty'},term ? 'No matching names.' : 'No visits are waiting for your reply.'));
  }
  search.addEventListener('input',update);
  const filter = (visitsOnly, text) => button(text,() => {
    timelineCache.visitsOnly = visitsOnly;
    filters.forEach((control,index) => control.setAttribute('aria-pressed',String(Boolean(index) === visitsOnly)));
    update();
  },{'aria-pressed':String(timelineCache.visitsOnly === visitsOnly)});
  const filters = [filter(false,'All'),filter(true,`To confirm (${waiting.length})`)];
  update();
  const controls = div('thread-filters',filters);
  controls.setAttribute('role','group');
  controls.setAttribute('aria-label','Show');
  return [controls,threads.length > 8 ? search : null,list].filter(Boolean);
}

function timelineSummary(detail) {
  const now = today();
  const past = detail.entries.filter(entry => entry.date <= now && !['Declined','Canceled'].includes(entry.visit_status));
  const visit = detail.entries.filter(entry => entry.kind === 'visit' && entry.date >= now
    && ['Proposed','Confirmed'].includes(entry.visit_status)).at(-1);
  const contact = past.find(entry => entry.kind !== 'application');
  const first = detail.entries.find(entry => entry.kind === 'application');
  return [`Applied ${formatDay(first.date)}.`,
    contact ? `Last contact was a ${contactKinds[contact.kind].toLowerCase()} on ${formatDay(contact.date)}.` : 'No contact logged yet.',
    visit ? `Next visit is ${formatDay(visit.date)}, ${visit.visit_status === 'Confirmed' ? 'confirmed' : visit.can_respond ? 'waiting for your reply' : 'waiting for a reply'}.` : null
  ].filter(Boolean).join(' ');
}

function visitTag(entry) {
  const [style,mark,text] = {Proposed:['action','!',entry.can_respond ? 'Needs your reply' : 'Awaiting reply'],Confirmed:['good','✓','Confirmed'],
    Declined:['','✕','Declined'],Canceled:['','✕','Canceled']}[entry.visit_status];
  return el('span',{class:'tag ' + style},el('span',{'aria-hidden':'true'},mark),text);
}

function timelineEntry(entry, coach) {
  const act = (action,data,message) => send(action,{entry:entry.id,...data},message);
  const small = (text,click,cls = 'text-button') => button(text,click,{class:cls,'aria-label':`${text}: ${contactKinds[entry.kind].toLowerCase()} on ${formatDay(entry.date)}`});
  const actions = entry.kind === 'visit' ? [
    entry.can_respond ? small('Confirm visit',() => act('visit-respond',{response:'Confirmed'},'Visit confirmed.'),'primary') : null,
    entry.can_respond ? small('Decline',() => act('visit-respond',{response:'Declined'},'Visit declined.'),null) : null,
    entry.can_cancel ? small('Cancel visit',() => {
      if (window.confirm('Cancel this visit?')) act('visit-cancel',{},'Visit canceled.');
    }) : null
  ] : coach && entry.id != null ? [
    small(entry.shared ? 'Make private' : 'Share with athlete',() => act('timeline-share',{shared:!entry.shared},
      entry.shared ? 'Entry is now private.' : 'Entry shared with the athlete.')),
    small('Delete',() => { if (window.confirm('Delete this entry?')) act('timeline-delete',{},'Entry deleted.'); })
  ] : [];
  const proposer = entry.kind === 'visit' && (entry.proposed_by === 'coach' ? (coach ? 'You proposed this visit.' : 'Proposed by the program.')
    : coach ? 'Proposed by the athlete.' : 'You asked for this visit.');
  return el('li',{class:'timeline-entry kind-' + entry.kind},el('span',{class:'timeline-dot'},icon(entry.kind)),
    div('timeline-copy',div('timeline-title',el('strong',{},entry.kind === 'application' ? 'Application submitted' : contactKinds[entry.kind]),
      entry.visit_status ? visitTag(entry) : null,
      coach && entry.id != null && entry.kind !== 'visit' ? el('span',{class:'tag'},entry.shared ? 'Shared' : [icon('lock'),'Private']) : null),
      entry.summary ? el('p',{class:'program-description'},entry.summary) : null,
      proposer ? el('p',{class:'muted'},proposer) : null,
      actions.some(Boolean) ? div('timeline-actions',actions) : null),
    dayTag(entry.date));
}

function contactForm(detail, coach) {
  const kind = coach ? el('select',{name:'kind'},['call','message','meet','visit'].map(value => el('option',{value},contactKinds[value]))) : null;
  const date = input('date','',{type:'date',required:true});
  const summary = el('textarea',{name:'summary',maxlength:1000,rows:3});
  const shared = input('shared','yes',{type:'checkbox'});
  const hint = el('small',{class:'muted'});
  const save = submit('Add to timeline');
  function update() {
    const visit = !coach || kind.value === 'visit';
    date.min = visit ? today() : '2000-01-01';
    date.max = visit || kind.value === 'meet' ? shiftedDay(730) : today();
    date.value = visit ? '' : date.value || today();
    summary.required = !visit;
    shared.disabled = visit;
    if (visit) shared.checked = true;
    hint.textContent = !coach ? 'The program sees your request and can confirm or decline it.'
      : visit ? 'The athlete always sees visits because they need to confirm them.' : 'Entries stay private unless you share them. TrackSpot doesn’t send messages.';
    save.textContent = !coach ? 'Request visit' : visit ? 'Propose visit' : 'Add to timeline';
  }
  kind?.addEventListener('change',() => { shared.checked = false; update(); });
  update();
  return div('card composer',div('composer-head',icon(coach ? 'call' : 'visit'),el('h3',{},coach ? 'Log contact' : 'Request a visit')),
    form(data => send('timeline-add',{id:detail.id,kind:kind?.value ?? 'visit',date:data.date,summary:data.summary,shared:shared.checked},
      coach && kind.value !== 'visit' ? 'Added to the timeline.' : 'Visit proposed.'),
      div('fields',kind ? field('Type',kind) : null,field('Date',date)),
      field(coach ? 'What happened or what’s planned' : 'Message to the program (optional)',summary),
      coach ? el('label',{class:'check'},shared,'Share with the athlete') : null,hint,save));
}

function privateNotes(detail) {
  return el('section',{class:'private-notes','aria-labelledby':'notes-title'},
    el('h2',{id:'notes-title'},icon('lock'),'Private notes'),
    el('p',{class:'muted'},'Only your program’s coach account can see these. They are never sent to athletes.'),
    detail.notes.length ? el('ul',{},detail.notes.map(note => el('li',{},el('p',{class:'program-description'},note.body),
      div('timeline-actions',el('small',{},dateTime(note.created)),button('Delete',() => {
        if (window.confirm('Delete this note?')) send('note-delete',{entry:note.id},'Note deleted.');
      },{class:'text-button','aria-label':'Delete note'}))))) : null,
    form(data => send('note-add',{id:detail.id,body:data.body},'Private note saved.'),
      field('New private note',el('textarea',{name:'body',required:true,maxlength:3000,rows:2})),submit('Save private note')));
}

function timelineDetail(detail, coach) {
  return [el('header',{class:'timeline-header'},el('h1',{},detail.name),el('p',{},timelineSummary(detail)),
    link(coach ? 'View recruit profile' : 'View program',(coach ? '#athlete/submissions/' : '#program/') + detail.id)),
    el('section',{'aria-labelledby':'timeline-title'},el('h2',{id:'timeline-title'},'Timeline'),
      el('ol',{class:'timeline-list'},detail.entries.map(entry => timelineEntry(entry,coach)))),
    contactForm(detail,coach),
    coach ? privateNotes(detail) : null].filter(Boolean);
}

function timelinePage(account, view) {
  const coach = account.role === 'coach';
  if (view === 'visits') timelineCache.visitsOnly = true;
  const chosen = /^\d+$/.test(view ?? '') ? Number(view) : null;
  const cache = timelineCache;
  const sidebar = el('nav',{class:'thread-list','aria-label':coach ? 'Recruits' : 'Programs'});
  const main = div('timeline-main');
  const layout = div('timeline-layout' + (chosen ? ' has-choice' : ''),sidebar,main);
  sidebar.addEventListener('scroll',() => { cache.scroll = sidebar.scrollTop; },{passive:true});

  async function showDetail(id) {
    const back = link(coach ? 'All recruits' : 'All programs','#timeline',{class:'timeline-back'});
    if (cache.details[id]) main.replaceChildren(back,...timelineDetail(cache.details[id],coach));
    else main.replaceChildren(back,loadingState('Loading timeline…'));
    try {
      const detail = await getHistory('timeline/' + id);
      const changed = JSON.stringify(detail) !== JSON.stringify(cache.details[id]);
      cache.details[id] = detail;
      if (changed) main.replaceChildren(back,...timelineDetail(detail,coach));
    } catch (error) {
      delete cache.details[id];
      main.replaceChildren(back,errorState('This timeline couldn’t load',error.message,() => showDetail(id)));
    }
  }
  function showThreads(selected) {
    const top = cache.scroll;
    sidebar.replaceChildren(el('h2',{class:'visually-hidden'},coach ? 'Recruits' : 'Programs'),...threadList(cache.threads,selected,coach));
    requestAnimationFrame(() => { sidebar.scrollTop = top; });
  }
  async function start() {
    let shown = null;
    if (cache.threads?.length) {
      shown = chosen ?? firstThread().id;
      showThreads(shown);
      showDetail(shown);
    } else {
      layout.replaceChildren(sidebar,main);
      sidebar.replaceChildren(loadingState('Loading timelines…'));
      main.replaceChildren(loadingState());
    }
    try {
      const {threads} = await getHistory('timeline');
      const changed = JSON.stringify(threads) !== JSON.stringify(cache.threads);
      cache.threads = threads;
      if (!threads.length) {
        layout.classList.add('is-empty');
        layout.replaceChildren(coach ? emptyState('No timelines yet','A timeline starts when an athlete applies to your program.')
          : emptyState('No timelines yet','Apply to a program to start a timeline with its coaches.',link('Browse programs','#programs',{class:'primary'})));
        return;
      }
      const selected = chosen ?? shown ?? firstThread().id;
      if (changed) showThreads(selected);
      if (shown !== selected) showDetail(selected);
    } catch (error) {
      layout.classList.add('is-empty');
      layout.replaceChildren(errorState('Timelines couldn’t load',error.message,() => {
        layout.classList.remove('is-empty');
        cache.threads = null;
        start();
      }));
    }
  }
  const firstThread = () => (cache.visitsOnly && cache.threads.find(thread => thread.visit_waiting)) || cache.threads[0];
  start();
  return layout;
}
