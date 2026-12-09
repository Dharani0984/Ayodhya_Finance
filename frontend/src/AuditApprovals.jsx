import React, {useEffect, useState} from 'react';

export default function AuditApprovals({request}) {
  const [filters, setFilters] = useState({user_id:'',module:'',entity:'',action:'',date_from:'',date_to:''});
  const [events, setEvents] = useState([]);
  const [pending, setPending] = useState([]);
  const [error, setError] = useState('');
  const [busy, setBusy] = useState(false);
  const query = Object.fromEntries(Object.entries(filters).filter(([,value])=>value!==''));
  const params = new URLSearchParams(query).toString();
  async function reload() {
    setError('');
    try {
      const [audit, approvals] = await Promise.all([
        request('/audit/events?'+params), request('/audit/pending-changes')
      ]);
      setEvents(audit.items||[]); setPending(approvals.items||[]);
    } catch (failure) {setError(failure.message);}
  }
  useEffect(()=>{reload();},[]);
  async function decide(id, approved) {
    const reason = approved ? '' : window.prompt('Enter rejection reason:');
    if (!approved && !reason?.trim()) return;
    setBusy(true); setError('');
    try {await request('/audit/pending-changes/'+id+'/decision',{approved,reason}); await reload();}
    catch (failure) {setError(failure.message);}
    finally {setBusy(false);}
  }
  return <>
    <div className="page-heading"><div><span className="eyebrow">CONTROL & GOVERNANCE</span><h1>Audit & approvals</h1><p>Review append-only activity and changes awaiting a checker.</p></div></div>
    {error&&<p className="alert" role="alert">{error}</p>}
    <section className="panel register"><div className="section-title"><div><span className="eyebrow">MAKER-CHECKER</span><h2>Pending approvals</h2></div><span className="status-pill">{pending.length} pending</span></div>
      {!pending.length?<p className="empty">No changes are waiting for your approval.</p>:<div className="table-scroll"><table><thead><tr><th>Module / entity</th><th>Change</th><th>Maker</th><th>Branch</th><th>Requested</th><th>Reason</th><th>Decision</th></tr></thead><tbody>
        {pending.map(item=><tr key={item.id}><td>{item.module} · {item.entity} {item.entity_id||''}</td><td>{item.operation}</td><td>{item.maker_name||item.maker_id} <small>{item.maker_role}</small></td><td>{item.branch_id||'—'}</td><td>{String(item.created_at||'').replace('T',' ').slice(0,19)}</td><td>{item.reason||'—'}</td><td><button disabled={busy} onClick={()=>decide(item.id,true)}>Approve</button> <button disabled={busy} onClick={()=>decide(item.id,false)}>Reject</button></td></tr>)}
      </tbody></table></div>}
    </section>
    <section className="panel register"><div className="section-title"><div><span className="eyebrow">APPEND-ONLY RECORD</span><h2>Audit log</h2></div><a className="secondary" href={'/api/audit/events/export.csv'+(params?'?'+params:'')}>Export CSV</a></div>
      <form className="audit-filters" onSubmit={event=>{event.preventDefault();reload();}}>{[['user_id','User ID'],['module','Module'],['entity','Entity'],['action','Action'],['date_from','From'],['date_to','To']].map(([key,label])=><label key={key}>{label}<input type={key.startsWith('date_')?'date':'text'} value={filters[key]} onChange={event=>setFilters({...filters,[key]:event.target.value})}/></label>)}<button className="accent">Filter</button></form>
      <div className="table-scroll"><table><thead><tr><th>When</th><th>Who / role</th><th>Branch</th><th>Module</th><th>Entity</th><th>Action</th><th>IP / request</th></tr></thead><tbody>{events.map(item=><tr key={item.id}><td>{String(item.occurred_at||'').replace('T',' ').slice(0,19)}</td><td>{item.actor_name||item.actor_id||'System'}<small>{item.actor_role}</small></td><td>{item.branch_id||'—'}</td><td>{item.module}</td><td>{item.entity} {item.entity_id||''}</td><td>{item.action}</td><td>{item.ip_address||'—'}<small>{item.request_id||''}</small></td></tr>)}</tbody></table></div>
      {!events.length&&<p className="empty">No audit events match these filters.</p>}
    </section>
  </>;
}
