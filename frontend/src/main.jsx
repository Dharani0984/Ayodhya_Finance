import React, {useEffect, useState} from 'react';
import {createRoot} from 'react-dom/client';
import './style.css';

async function request(path, payload) {
  const response = await fetch('/api' + path, {
    method: payload === undefined ? 'GET' : 'POST',
    headers: {'Content-Type': 'application/json'},
    body: payload === undefined ? undefined : JSON.stringify(payload),
  });
  const data = await response.json();
  if (!response.ok) throw new Error(typeof data.detail === 'string' ? data.detail : 'Check the entered values.');
  return data;
}

function App() {
  const [session, setSession] = useState(() => JSON.parse(localStorage.getItem('employee') || 'null'));
  const [branch, setBranch] = useState(() => Number(new URLSearchParams(location.search).get('branch')) || session?.branches[0]);
  const [cases, setCases] = useState([]);
  const [options, setOptions] = useState(null);
  const [detail, setDetail] = useState(null);
  const [error, setError] = useState('');
  const [stage, setStage] = useState('');
  const number = new URLSearchParams(location.search).get('case');
  const base = '/branches/' + branch;
  async function load() {
    if (!session || !branch) return;
    try {
      if (number) setDetail(await request(base + '/cases/' + encodeURIComponent(number)));
      else setCases(await request(base + '/cases'));
    } catch (failure) {setError(failure.message);}
  }
  useEffect(() => {
    setStage(''); setOptions(null); setCases([]); setDetail(null); setError('');
    load();
  }, [session, branch]);

  async function signIn(event) {
    event.preventDefault(); setError('');
    try {
      const data = await request('/login', Object.fromEntries(new FormData(event.currentTarget)));
      localStorage.setItem('employee', JSON.stringify(data));
      setBranch(data.branches.includes(branch) ? branch : data.branches[0]); setSession(data);
    } catch (failure) {setError(failure.message);}
  }
  async function createCase(event) {
    event.preventDefault(); setError('');
    try {
      await request(base + '/cases', Object.fromEntries(new FormData(event.currentTarget)));
      setOptions(null); await load();
    } catch (failure) {setError(failure.message);}
  }
  async function submitCase() {
    setError('');
    try {await request(base + '/cases/' + encodeURIComponent(number) + '/submit', {}); await load();}
    catch (failure) {setError(failure.message);}
  }
  const visible = stage ? cases.filter(row => row.stage === stage) : cases;
  const caseLink = row => '?branch=' + branch + '&case=' + encodeURIComponent(row.application_number);

  return <>
    <header><b>Ayodhya Finance</b>{session && <span>{session.employee_code} <button onClick={async () => {try {await request('/logout', {});localStorage.removeItem('employee');setSession(null);setBranch(undefined);} catch (failure) {setError(failure.message);}}}>Sign out</button></span>}</header>
    <main>
      {error && <p role="alert">{error}</p>}
      {!session ? <form className="card login" onSubmit={signIn}><h1>Employee sign in</h1>
        <label>Mobile, email or employee code<input name="identifier" required autoComplete="username" /></label>
        <label>Password<input name="password" type="password" required autoComplete="current-password" /></label>
        <button className="accent">Sign in</button>
      </form> : !branch ? <p>No branch assigned.</p> : number ? detail && <section className="card">
        <h1>{detail.application_number}</h1><p>Branch {branch} · {detail.product_code} · {detail.stage} / {detail.sub_stage}</p>
        <dl><dt>Customer ID</dt><dd>{detail.customer_id}</dd><dt>Requested amount</dt><dd>₹{detail.requested_amount}</dd><dt>Tenure</dt><dd>{detail.tenure_months} months</dd></dl>
        {detail.stage === 'Sales' && <button className="accent" onClick={submitCase}>Submit to Pre-Ops</button>}
      </section> : <>
        <section className="card"><div className="toolbar"><h1>Loan origination</h1>
          <label>Branch<select value={branch} onChange={event => setBranch(Number(event.target.value))}>{session.branches.map(id => <option key={id}>{id}</option>)}</select></label>
          <button className="accent" onClick={async () => {try {setOptions(await request(base + '/entry-options'));} catch (failure) {setError(failure.message);}}}>Create application</button>
        </div><div className="toolbar">{['', 'Sales', 'Pre-Ops'].map(item => <button key={item} aria-pressed={stage === item} onClick={() => setStage(item)}>{item || 'All'} · {item ? cases.filter(row => row.stage === item).length : cases.length}</button>)}</div></section>
        {options && <form className="card" onSubmit={createCase}><h2>New application</h2>
          <label>Customer<select name="customer_id" required>{options.customers.map(item => <option value={item.id} key={item.id}>{item.full_name}</option>)}</select></label>
          <label>Product<select name="product_version_id" required>{options.products.map(item => <option value={item.id} key={item.id}>{item.product_code} / {item.sub_product_code}</option>)}</select></label>
          <label>Amount<input type="number" name="amount" min="1" step="0.01" required /></label>
          <label>Tenure in months<input type="number" name="tenure_months" min="1" required /></label>
          <button className="accent">Save draft</button>
        </form>}
        <section className="card"><h2>{stage || 'Application register'}</h2><table><thead><tr><th>Application</th><th>Product</th><th>Stage</th><th>Amount</th></tr></thead><tbody>{visible.map(row => <tr key={row.id}><td><a href={caseLink(row)} target="_blank">{row.application_number}</a></td><td>{row.product_code}</td><td>{row.stage}</td><td>₹{row.requested_amount}</td></tr>)}</tbody></table>{!visible.length && <p>No applications in this queue.</p>}</section>
      </>}
    </main>
  </>;
}

createRoot(document.getElementById('root')).render(<App />);
