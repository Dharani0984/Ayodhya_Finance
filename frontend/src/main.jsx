import React, {useEffect, useState} from 'react';
import {createRoot} from 'react-dom/client';
import logo from './assets/ayodhya-finance.webp';
import EmployeeAccess from './EmployeeAccess';
import './style.css';

async function request(path, payload) {
  const response = await fetch('/api' + path, {
    method: payload === undefined ? 'GET' : 'POST',
    headers: {'Content-Type': 'application/json'},
    body: payload === undefined ? undefined : JSON.stringify(payload),
  });
  const data = response.headers.get('content-type')?.includes('application/json')
    ? await response.json().catch(() => null) : null;
  if (!response.ok || data === null) {
    const message = response.status >= 500 || data === null
      ? 'Unable to reach the API. Check that FastAPI is running on port 8000.'
      : 'Check the entered values.';
    throw new Error(typeof data?.detail === 'string' ? data.detail : message);
  }
  return data;
}

const businessDate = new Intl.DateTimeFormat('en-CA', {timeZone: 'Asia/Kolkata', year: 'numeric', month: '2-digit', day: '2-digit'});
const dayLabel = new Intl.DateTimeFormat('en-IN', {timeZone: 'Asia/Kolkata', weekday: 'short'});

const iconPaths = {
  dashboard: 'M3 3h7v7H3z M14 3h7v7h-7z M3 14h7v7H3z M14 14h7v7h-7z',
  register: 'M5 3h14v18H5z M8 8h8 M8 12h8 M8 16h5',
  access: 'M12 3l8 3v5c0 5-4 8-8 10-4-2-8-5-8-10V6z M8 12l3 3 5-6',
  calendar: 'M3 6h18v15H3z M7 3v6 M17 3v6 M3 11h18 M7 15h4',
};
function WorkspaceIcon({name}) {
  return <svg className="workspace-icon" width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.65" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true"><path d={iconPaths[name]} /></svg>;
}

function Activity({cases}) {
  const today = Date.now();
  const counts = new Map();
  for (const record of cases) {
    if (!record.created_at) continue;
    const date = new Date(record.created_at + (/Z$|[+-]\d{2}:\d{2}$/.test(record.created_at) ? '' : 'Z'));
    if (Number.isNaN(date.getTime())) continue;
    const key = businessDate.format(date);
    counts.set(key, (counts.get(key) || 0) + 1);
  }
  const days = Array.from({length: 7}, (_, index) => {
    const date = new Date(today - (6 - index) * 86400000);
    return {label: dayLabel.format(date), count: counts.get(businessDate.format(date)) || 0};
  });
  const peak = Math.max(1, ...days.map(day => day.count));
  return <section className="panel activity">
    <div className="widget-heading"><div><h2>Application activity</h2><small>Applications created · last 7 days (IST)</small></div><strong>{days.reduce((total, day) => total + day.count, 0)}</strong></div>
    <div className="activity-chart" aria-label="Applications created by day">
      {days.map(day => <div className="activity-day" key={day.label}>
        <div className="activity-bar-area"><div className="activity-bar" style={{height: day.count ? (day.count / peak * 80 + 12) + '%' : '3px'}}><span>{day.count}</span></div></div>
        <small>{day.label}</small>
      </div>)}
    </div>
  </section>;
}

function readEmployeeSession() {
  try {
    const employee = JSON.parse(localStorage.getItem('employee') || 'null');
    return employee && Array.isArray(employee.branches) ? employee : null;
  } catch {
    return null;
  }
}

function App() {
  const [session, setSession] = useState(readEmployeeSession);
  const [branch, setBranch] = useState(() => Number(new URLSearchParams(location.search).get('branch')) || session?.branches?.[0]);
  const [cases, setCases] = useState([]);
  const [options, setOptions] = useState(null);
  const [detail, setDetail] = useState(null);
  const [history, setHistory] = useState([]);
  const [error, setError] = useState('');
  const [period, setPeriod] = useState('All dates');
  const [inspectedStage, inspectStage] = useState('');
  const [stage, setStage] = useState('');
  const [subStageFilter, setSubStageFilter] = useState('');
  const [search, setSearch] = useState('');
  const [busy, setBusy] = useState(false);
  const [page, setPage] = useState('dashboard');
  const [detailTab, setDetailTab] = useState('Borrower');
  const [viewedSubstage, setViewedSubstage] = useState('');
  const [productFilter, setProductFilter] = useState('');
  const [subProductFilter, setSubProductFilter] = useState('');
  const number = new URLSearchParams(location.search).get('case');
  const base = '/branches/' + branch;
  async function load() {
    if (!session || !branch) return;
    try {
      if (number) {
        const path = base + '/cases/' + encodeURIComponent(number);
        const [record, movements] = await Promise.all([request(path), request(path + '/history')]);
        setDetail(record);
        setHistory(movements);
      }
      else setCases(await request(base + '/cases'));
    } catch (failure) {setError(failure.message);}
  }
  useEffect(() => {
    setStage(''); setSearch(''); setOptions(null); setCases([]); setDetail(null); setError('');
    load();
  }, [session, branch]);
  useEffect(() => {inspectStage('');setViewedSubstage('');setDetailTab('Borrower');}, [number]);

  async function signIn(event) {
    event.preventDefault(); setError(''); setBusy(true);
    try {
      const data = await request('/login', Object.fromEntries(new FormData(event.currentTarget)));
      localStorage.setItem('employee', JSON.stringify(data));
      setPage('dashboard');
      setBranch(data.branches.includes(branch) ? branch : data.branches[0]); setSession(data);
    } catch (failure) {setError(failure.message);} finally {setBusy(false);}
  }
  async function createCase(event) {
    event.preventDefault(); setError(''); setBusy(true);
    try {
      await request(base + '/cases', Object.fromEntries(new FormData(event.currentTarget)));
      setOptions(null); await load();
    } catch (failure) {setError(failure.message);} finally {setBusy(false);}
  }
  async function submitCase() {
    setError('');
    try {await request(base + '/cases/' + encodeURIComponent(number) + '/submit', {}); await load();}
    catch (failure) {setError(failure.message);}
  }
  const money = new Intl.NumberFormat('en-IN', {style: 'currency', currency: 'INR', maximumFractionDigits: 2});
  const stages = ['Sales', 'Pre-Ops', 'Credit', 'Pre-Sanction', 'Sanction', 'Post-Ops', 'Disbursement', 'QC'];
  const stageSubstages = {
    Sales:['Lead Registration','Application Entry','PSR Upload','Sales Submission'],
    'Pre-Ops':['KYC Verification','Document Scrutiny','Query Clearance'],
    Credit:['Credit Allocation','Credit Appraisal','Deviation Review','Credit Recommendation'],
    'Pre-Sanction':['Conditions Review','Pre-Sanction Credit'],
    Sanction:['Sanction Decision','Generate Sanction Order'],
    'Post-Ops':['Agreement and KFS Verification','eSign','Pre-disbursement Clearance'],
    Disbursement:['Disbursement Request','Disbursement Approval','Disbursement'],
    QC:['Quality Check','Completed','Rework']
  };
  const review = {
    Credit: ['CREDIT', 'credit-recommendation', 'Recommend for Pre-Sanction'],
    'Pre-Sanction': ['PRESANCTION', 'conditions-review', 'Send for sanction decision'],
    Sanction: ['SANCTION', 'sanction-decision', 'Record sanction decision']
  }[detail?.stage];
  const today = businessDate.format(new Date());
  const lastMonth = new Date(today.slice(0, 7) + '-01T12:00:00Z');
  lastMonth.setUTCMonth(lastMonth.getUTCMonth() - 1);
  const periods = ['All dates', 'Today', 'This month', 'Last month'];
  function inPeriod(row, choice) {
    if (choice === 'All dates') return true;
    if (!row.created_at) return false;
    const date = new Date(row.created_at + (/Z$|[+-]\d{2}:\d{2}$/.test(row.created_at) ? '' : 'Z'));
    if (Number.isNaN(date.getTime())) return false;
    const day = businessDate.format(date);
    if (choice === 'Today') return day === today;
    return day.slice(0, 7) === (choice === 'This month' ? today : businessDate.format(lastMonth)).slice(0, 7);
  }
  const viewedStage = inspectedStage || detail?.stage;
  const stageHistory = history.filter(item => item.from_stage === viewedStage || item.to_stage === viewedStage);
  const activeSubstage = viewedStage && detail
    ? viewedSubstage || (viewedStage === detail.stage ? detail.sub_stage : stageSubstages[viewedStage]?.[0])
    : '';
  const isCurrentSubstage = Boolean(detail && viewedStage === detail.stage &&
    activeSubstage?.toLowerCase() === detail.sub_stage?.toLowerCase());
  const matchingCases = cases.filter(row => (!productFilter || row.product_code === productFilter) &&
    (!subProductFilter || row.sub_product_code === subProductFilter));
  const visible = matchingCases.filter(row => inPeriod(row, period)).filter(row => (!stage || row.stage === stage) &&
    (!subStageFilter || row.sub_stage === subStageFilter) &&
    [row.application_number, row.customer_name, row.product_code, row.stage, row.sub_stage].some(value => String(value||'').toLowerCase().includes(search.trim().toLowerCase())));
  const dashboardRows = matchingCases.filter(row => inPeriod(row, period));
  const stageCount = name => dashboardRows.filter(row => row.stage === name).length;
  const dashboardMetric = (label,choice) => {
    const rows=matchingCases.filter(row=>inPeriod(row,choice));
    if(label==='Logins') return rows.length;
    if(label==='Bureau Cleared'||label==='RTD'||label==='Insurance (Current Month)') return 0;
    if(label==='Submitted') return rows.filter(row=>row.status!=='Draft').length;
    if(label==='Disbursed') return rows.filter(row=>row.stage==='Disbursement'||row.status==='Disbursed').length;
    if(label==='Sanctioned') return rows.filter(row=>row.stage==='Sanction'&&row.status==='Approved').length;
    if(label==='Pre-Sanction / Post-Ops') return rows.filter(row=>row.stage==='Pre-Sanction'||row.stage==='Post-Ops').length;
    if(label==='Pre-Sanction Credit') return rows.filter(row=>row.stage==='Pre-Sanction').length;
    if(label==='Credit Approved') return rows.filter(row=>row.stage==='Credit'&&row.status==='Approved').length;
    if(label==='Rejected') return rows.filter(row=>/reject|declin/i.test(String(row.status||''))).length;
    return rows.filter(row=>row.stage===label).length;
  };
  const dashboardGroups = [
    [{label:'Logins'},{label:'Bureau Cleared'},{label:'Submitted'},{label:'Disbursed'}],
    [{label:'Pre-Ops'},{label:'Credit'},{label:'Sanctioned'},{label:'RTD'},{label:'Pre-Sanction / Post-Ops'}],
    [{label:'Pre-Sanction Credit'},{label:'Credit Approved'},{label:'QC'},{label:'Rejected'},{label:'Insurance (Current Month)'}],
  ];
  const lastUpdated = row => row.created_at ? new Date(row.created_at + (/Z$|[+-]\d{2}:\d{2}$/.test(row.created_at) ? '' : 'Z')).toLocaleDateString('en-IN') : '—';
  const caseLink = row => '?branch=' + branch + '&case=' + encodeURIComponent(row.application_number);
  const alert = error && <p className="alert" role="alert">{error}</p>;

  async function signOut() {
    try {
      await request('/logout', {});
      localStorage.removeItem('employee');
      setSession(null);
      setBranch(undefined);
    } catch (failure) {setError(failure.message);}
  }

  async function openEntry() {
    setError('');
    try {setOptions(await request(base + '/entry-options'));}
    catch (failure) {setError(failure.message);}
  }

  if (!session) return <main className="login-layout">
    <div className="login-masthead">
      <img src={logo} className="auth-logo" alt="Ayodhya Finance" />
      <h1>Employee workspace</h1>
    </div>
    <section className="login-content">
      <form className="login-form" onSubmit={signIn}>
        <h2>Employee sign in</h2>
        {alert}
        <label>Mobile number, email or employee code<input name="identifier" required autoComplete="username" placeholder="Enter your sign-in ID" /></label>
        <label>Password<input name="password" type="password" required autoComplete="current-password" placeholder="Enter your password" /></label>
        <button className="accent" disabled={busy}>{busy ? 'Signing in…' : 'Sign in'}</button>
      </form>
    </section>
  </main>;

  return <>
    <header className="topbar">
      <a href={location.pathname} className="wordmark"><img src={logo} alt="Ayodhya Finance" /><span>Loan Origination</span></a>
      <div className="top-tools">
        {!number && branch && <label className="branch-switch">Branch<select aria-label="Branch" value={branch} onChange={event => setBranch(Number(event.target.value))}>{session.branches.map(id => <option key={id} value={id}>Branch {id}</option>)}</select></label>}
        <details className="profile-menu"><summary><span className="avatar" aria-hidden="true">{session.employee_code.slice(0, 2)}</span><span>Profile</span></summary>
          <div className="profile-popover"><strong>{session.employee_code}</strong><small>Assigned branches · {session.branches.join(', ') || '—'}</small><button onClick={signOut}>Sign out</button></div>
        </details>
      </div>
    </header>
    <div className="branch-layout">
    <aside className="branch-sidebar"><nav aria-label="Branch workspace">
      {Object.entries({dashboard:'Dashboard', register:'Application register', ...(session.access_admin ? {access:'Employee access'} : {})}).map(([key,label]) =>
        <button title={label} aria-label={label} key={key} aria-current={page === key ? 'page' : undefined} onClick={() => {setPage(key);setOptions(null);setStage('');setPeriod('All dates');setSearch('');setProductFilter('');setSubProductFilter('');}}><WorkspaceIcon name={key} /><span>{label}</span></button>)}
    </nav></aside>
    <main className="workspace">
      {alert}
      {!branch ? <p>No branch assigned.</p> : number ? detail && <>
        <div className="application-meta-bar">
          <div><span>Lender</span><strong>Ayodhya Finance</strong></div><div><span>Product</span><strong>{detail.product_code}</strong></div>
          <div><span>Loan type</span><strong>LAP</strong></div><div><span>Stage</span><strong>{detail.stage}</strong></div>
          <div><span>Status</span><strong>{detail.status}</strong></div><div className="meta-app-id"><span>Application</span><strong>{detail.application_number}</strong></div>
        </div>
        <div className="application-tabs" aria-label="Application sections">
          {['Borrower','Guarantor','PSR','Bureau','Deviation','Query','Stage','Financial','Rejected Docs','TAT'].map(label=><button key={label} className={detailTab === label ? 'selected' : ''} type="button" aria-pressed={detailTab === label} onClick={()=>setDetailTab(label)}>{label}</button>)}
        </div>
        <div className="application-layout">
          <aside className="application-nav"><small>APPLICATION STAGES</small>
            {stages.map((label,index) => <button type="button" key={label} aria-current={viewedStage === label ? 'step' : undefined} onClick={() => {inspectStage(label);setViewedSubstage('');}}>
              <span className={detail.stage === label ? 'step-indicator current' : 'step-indicator'}>{index + 1}</span><span>{label}</span>
            </button>)}
          </aside>
          <nav className="stage-substage-nav" aria-label={`${viewedStage} sub-stages`}>
            <span className="substage-heading">{viewedStage} sub-stages</span>
            {(stageSubstages[viewedStage] || []).map(label=>{
              const count=matchingCases.filter(row=>row.stage===viewedStage&&row.sub_stage.toLowerCase()===label.toLowerCase()).length;
              const current=viewedStage===detail.stage&&detail.sub_stage.toLowerCase()===label.toLowerCase();
              const selected=(viewedSubstage|| (viewedStage===detail.stage?detail.sub_stage:stageSubstages[viewedStage]?.[0]))===label;
              return <button key={label} type="button" className={selected?'selected':''} aria-current={current?'step':undefined} onClick={()=>setViewedSubstage(label)}><span>{label}</span><small>{count}</small></button>;
            })}
          </nav>
          <div className="application-content">
        <section className="panel case-summary">
          <div className="page-heading"><div><a className="breadcrumb" href={location.pathname + '?branch=' + branch}>Application register</a><h1>{detail.application_number}</h1></div><span className="status-pill">{detail.stage}</span></div>
          <dl className="facts">{Object.entries({'Branch': branch, 'Product': detail.product_code, 'Customer ID': detail.customer_id, 'Requested amount': money.format(detail.requested_amount), 'Tenure': detail.tenure_months + ' months', 'Current sub-stage': detail.sub_stage}).map(([label, value]) => <div key={label}><dt>{label}</dt><dd>{value}</dd></div>)}</dl>
        </section>
        <section className="panel workflow">
          <div className="section-title"><div><span className="eyebrow">{viewedStage}</span><h2>{activeSubstage}</h2></div><span className="status-pill">{isCurrentSubstage ? detail.status : viewedStage===detail.stage?'Not reached':stageHistory.length + ' updates'}</span></div>
          {!isCurrentSubstage && <p className="muted-copy">{viewedStage!==detail.stage&&stageHistory.length ? 'Movement recorded for this stage.' : 'No activity recorded for this sub-stage yet.'}</p>}
          {isCurrentSubstage && detail.stage === 'Sales' && (session.entry_branches?.includes(branch) ?? true) && <button className="accent" onClick={submitCase}>Submit to Pre-Ops <span aria-hidden="true">→</span></button>}
        </section>
        {isCurrentSubstage && detail.stage === 'Pre-Ops' && session.preops_branches?.includes(branch) && <form className="panel entry" onSubmit={async event => {
          event.preventDefault();
          setBusy(true);
          setError('');
          try {
            await request(base + '/cases/' + encodeURIComponent(number) + '/preops-complete',
              Object.fromEntries(new FormData(event.currentTarget)));
            await load();
          } catch (failure) {setError(failure.message);}
          finally {setBusy(false);}
        }}>
          <label>Pre-Ops review remarks<input name="remarks" required maxLength={500} /></label>
          <button className="accent" disabled={busy}>Complete review and send to Credit</button>
        </form>}
        {isCurrentSubstage && detail.stage === 'Sanction' && detail.status === 'Awaiting Decision' && session.review_roles?.some(([id,role]) => id === branch && role === 'SANCTION') &&
          <form className="panel entry" onSubmit={async event => {
            event.preventDefault();
            const payload = Object.fromEntries(new FormData(event.currentTarget));
            setBusy(true); setError('');
            try { await request(base + '/cases/' + encodeURIComponent(number) + '/sanction-decision', payload); await load(); }
            catch (failure) {setError(failure.message);}
            finally {setBusy(false);}
          }}>
            <h2>Sanction decision</h2>
            <label>Decision<select name="decision"><option value="APPROVE">Approve</option><option value="DECLINE">Decline</option></select></label>
            <div className="form-grid">
              <label>Sanctioned amount<input name="sanctioned_amount" type="number" min="1" step="0.01" /></label>
              <label>Annual interest rate (%)<input name="annual_interest_rate" type="number" min="0.0001" max="100" step="0.0001" /></label>
              <label>Tenure (months)<input name="tenure_months" type="number" min="1" max="600" /></label>
            </div>
            <label>Decision remarks<textarea name="remarks" maxLength={500} required /></label>
            <button className="accent" disabled={busy}>Save decision</button>
          </form>}
        {review && isCurrentSubstage && session.review_roles?.some(([id,role]) => id === branch && role === review[0]) &&
          <form className="panel entry" onSubmit={async event => {
            event.preventDefault();
            const payload = Object.fromEntries(new FormData(event.currentTarget));
            setBusy(true); setError('');
            try {
              await request(base + '/cases/' + encodeURIComponent(number) + '/reviews/' + review[1], payload);
              inspectStage(''); await load();
            } catch (failure) {setError(failure.message);}
            finally {setBusy(false);}
          }}>
            <label>Review remarks<textarea name="remarks" maxLength={500} required /></label>
            <button className="accent" disabled={busy}>{review[2]}</button>
          </form>}
        <section className="panel register">
          <div className="register-head"><h2>{viewedStage} history</h2></div>
          {stageHistory.length ? <div className="table-scroll"><table>
            <thead><tr><th>From</th><th>To</th><th>Remarks</th><th>Employee ID</th><th>Time in stage</th></tr></thead>
            <tbody>{stageHistory.map(item => <tr key={item.id}><td>{item.from_stage}</td><td>{item.to_stage}</td><td>{item.remarks || '—'}</td><td>{item.actor_id}</td><td>{item.elapsed_seconds} s</td></tr>)}</tbody>
          </table></div> : <p className="empty">No stage movements recorded yet.</p>}
        </section>
          </div>
        </div>
      </> : page === 'access' && session.access_admin ? <EmployeeAccess key={branch} branch={branch} request={request} /> : <>
        <div className="page-heading"><div><span className="eyebrow">BRANCH {branch} · LOS WORKSPACE</span><h1>{page === 'register' ? 'Application register' : 'Loan origination'}</h1></div>{(session.entry_branches?.includes(branch) ?? true) && <button className="accent" onClick={openEntry}><span aria-hidden="true">＋</span> Create application</button>}</div>
        {page === 'dashboard' && <div className="reference-dashboard">
          <section className="dashboard-toolbar" aria-label="Dashboard filters">
            <div className="dashboard-filters">
              <label>Product<select aria-label="Product" value={productFilter} onChange={event=>{setProductFilter(event.target.value);setStage('');}}><option value="">Select Product</option>{[...new Set(cases.map(row=>row.product_code))].sort().map(value=><option key={value}>{value}</option>)}</select></label>
              <label>Branch<select aria-label="Branch" value={branch} onChange={event=>setBranch(Number(event.target.value))}>{session.branches.map(id=><option key={id} value={id}>Branch {id}</option>)}</select></label>
              <label>Sub product<select aria-label="Sub product" value={subProductFilter} onChange={event=>{setSubProductFilter(event.target.value);setStage('');}}><option value="">Select Sub Product</option>{[...new Set(cases.filter(row=>!productFilter||row.product_code===productFilter).map(row=>row.sub_product_code))].sort().map(value=><option key={value}>{value}</option>)}</select></label>
              <label className="period-filter"><span className="sr-only">Date period</span><select aria-label="Date period" value={period} onChange={event=>{setPeriod(event.target.value);setStage('');}}>{periods.map(value=><option key={value}>{value}</option>)}</select></label>
              <button className="accent" type="button" onClick={()=>setSearch('')}>Go</button>
            </div>
          </section>
          <section className="dashboard-stat-grid" aria-label="Application status metrics">
            {dashboardGroups.map((group,index)=><div className={'dashboard-stat-row row-'+group.length} key={index}>{group.map((card,cardIndex)=><button className="dashboard-stat" key={card.label} onClick={()=>{const target=stages.find(name=>card.label.includes(name));setStage(target||'');setSubStageFilter('');setPage('register');}}>
              <span className="dashboard-stat-icon" aria-hidden="true">{['◉','◌','▣','₹','⌂','▤','✓','↗','⌕','▧','♧','◷','×','◉'][index===0?cardIndex:index===1?4+cardIndex:9+cardIndex]}</span><span className="dashboard-stat-title">{card.label}</span><small>Today <strong>{dashboardMetric(card.label,'Today')}</strong></small><small>Current Month <strong>{dashboardMetric(card.label,'This month')}</strong></small><small>Last Month <strong>{dashboardMetric(card.label,'Last month')}</strong></small>
            </button>)}</div>)}
          </section>
          <section className="dashboard-chart-grid" aria-label="Portfolio analytics">
            <article className="dashboard-widget"><h2>♧&nbsp; Current Performance</h2><div className="chart-switch"><button>Graph</button><button>Data</button></div><div className="bar-chart">{stages.slice(0,5).map((label,index)=><div key={label}><span style={{height:(stageCount(label)?Math.max(8,stageCount(label)*24):4)+'px'}}/><small>{label}</small></div>)}</div></article>
            <article className="dashboard-widget"><h2>♧&nbsp; Bureau Cleared</h2><div className="chart-switch"><button>Graph</button><button>Data</button></div><div className="empty-chart"><span>No bureau data available</span></div></article>
            <article className="dashboard-widget"><h2>♧&nbsp; Lending Partners</h2><div className="chart-switch"><button>Graph</button><button>Data</button></div><div className="empty-chart"><span>No partner data available</span></div></article>
          </section>
          <section className="dashboard-wide-widget"><h2>▤&nbsp; Cluster Performance</h2><div className="cluster-toolbar"><span>Branch {branch}</span><span>Current month</span><span>Last month</span></div><div className="cluster-summary"><strong>Branch total</strong><span>{dashboardRows.length} applications</span><span>—</span><span>—</span></div></section>
          <section className="dashboard-lower-grid">
            <article className="dashboard-table-widget"><h2>▤&nbsp; Approval Requests</h2><div className="table-scroll"><table><thead><tr><th>App ID</th><th>Loan Amount</th><th>Requested By</th><th>Requested Date</th><th>Requested To</th><th>Status</th></tr></thead><tbody>{dashboardRows.filter(row=>row.status!=='Draft').slice(0,6).map(row=><tr key={row.id}><td><a href={caseLink(row)} target="_blank" rel="noopener">{row.application_number}</a></td><td>{money.format(row.requested_amount)}</td><td>Employee {row.user_id}</td><td>{lastUpdated(row)}</td><td>{row.stage}</td><td>{row.status}</td></tr>)}</tbody></table></div>{!dashboardRows.some(row=>row.status!=='Draft')&&<p className="empty">No approval requests</p>}</article>
            <article className="dashboard-table-widget"><h2>▤&nbsp; Queries</h2><div className="table-scroll"><table><thead><tr><th>Query ID</th><th>Application</th><th>Raised By</th><th>Query</th><th>Raised At</th></tr></thead><tbody><tr><td colSpan="5" className="no-query">No query records available</td></tr></tbody></table></div></article>
          </section>
        </div>}
        {options && <form className="panel entry" onSubmit={createCase}><div className="register-head"><h2>New application</h2><button type="button" onClick={() => setOptions(null)}>Cancel</button></div>
          <div className="form-grid">
            <label>Customer<select name="customer_id" required>{options.customers.map(item => <option value={item.id} key={item.id}>{item.full_name}</option>)}</select></label>
            <label>Product<select name="product_version_id" required>{options.products.map(item => <option value={item.id} key={item.id}>{item.product_code} / {item.sub_product_code}</option>)}</select></label>
            <label>Amount (₹)<input type="number" name="amount" min="1" step="0.01" required /></label>
            <label>Tenure in months<input type="number" name="tenure_months" min="1" required /></label>
          </div>
          <button className="accent" disabled={busy}>{busy ? 'Saving…' : 'Save draft'}</button>
        </form>}
        {page === 'register' && <section id="register" className="panel register">
          <div className="register-head"><div><h2>{stage ? stage + ' applications' : 'Application register'}</h2><small>{period} · {visible.length} records</small></div><input className="search" type="search" aria-label="Search applications" placeholder="Search applications" value={search} onChange={event => setSearch(event.target.value)} /></div>
          <nav className="register-stage-filters" aria-label="Filter by stage"><button className={!stage?'selected':''} onClick={()=>{setStage('');setSubStageFilter('');}}>All <small>{matchingCases.filter(row=>inPeriod(row,period)).length}</small></button>{stages.map(name=><button key={name} className={stage===name?'selected':''} onClick={()=>{setStage(name);setSubStageFilter('');}}>{name}<small>{matchingCases.filter(row=>inPeriod(row,period)&&row.stage===name).length}</small></button>)}</nav>
          {stage && <nav className="register-substage-filters" aria-label={`${stage} sub-stage filter`}>{(stageSubstages[stage]||[]).map(name=><button key={name} className={subStageFilter===name?'selected':''} onClick={()=>setSubStageFilter(subStageFilter===name?'':name)}>{name}<small>{matchingCases.filter(row=>inPeriod(row,period)&&row.stage===stage&&row.sub_stage.toLowerCase()===name.toLowerCase()).length}</small></button>)}</nav>}
          <div className="table-scroll"><table><thead><tr><th>Application ID</th><th>Customer</th><th>Product</th><th>Stage</th><th>Sub-stage</th><th>Requested amount</th><th>Created</th><th>Status</th></tr></thead><tbody>{visible.map(row => <tr key={row.id}><td><a href={caseLink(row)} target="_blank" rel="noopener">{row.application_number} <span aria-hidden="true">↗</span></a></td><td>{row.customer_name||'—'}</td><td>{row.product_code}{row.sub_product_code?' / '+row.sub_product_code:''}</td><td><span className="status-pill">{row.stage}</span></td><td><strong className="substage-cell">{row.sub_stage}</strong></td><td>{money.format(row.requested_amount)}</td><td>{lastUpdated(row)}</td><td>{row.status}</td></tr>)}</tbody></table></div>
          {!visible.length && <p className="empty">{search ? 'No matching applications.' : 'No applications in this queue.'}</p>}
        </section>}
      </>}
    </main></div>
  </>;
}

createRoot(document.getElementById('root')).render(<App />);
