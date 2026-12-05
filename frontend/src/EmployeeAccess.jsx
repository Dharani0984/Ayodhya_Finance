import React, {useEffect, useState} from 'react';

export default function EmployeeAccess({branch, request}) {
  const [data, setData] = useState(null);
  const [error, setError] = useState('');
  const [saving, setSaving] = useState(false);
  const route = '/branches/' + branch + '/employee-access';

  useEffect(() => {
    let active = true;
    setData(null);
    setError('');
    request(route).then(value => {if (active) setData(value);})
      .catch(failure => {if (active) setError(failure.message);});
    return () => {active = false;};
  }, [route, request]);

  async function update(employee_id, role_id, grant) {
    setSaving(true);
    setError('');
    try {
      await request(route, {employee_id, role_id, grant});
      setData(await request(route));
    } catch (failure) {
      setError(failure.message);
    } finally {
      setSaving(false);
    }
  }

  const staff = new Map(data?.employees.map(employee => [employee.id, employee.employee_code]));
  const roles = new Map(data?.roles.map(role => [role.id, role.code]));

  return <>
    <div className="page-heading"><div><span className="breadcrumb">Branch {branch}</span><h1>Employee access</h1></div></div>
    {error && <p className="alert" role="alert">{error}</p>}
    {!data ? !error && <p>Loading employee access…</p> : <>
      <form className="panel entry" onSubmit={event => {
        event.preventDefault();
        const fields = new FormData(event.currentTarget);
        update(Number(fields.get('employee')), Number(fields.get('role')), true);
      }}>
        <h2>Assign a branch role</h2>
        <div className="form-grid access-fields">
          <label>Employee<select required name="employee"><option value="">Select employee</option>{data.employees.map(employee => <option value={employee.id} key={employee.id}>{employee.employee_code}</option>)}</select></label>
          <label>Role<select required name="role"><option value="">Select role</option>{data.roles.filter(role => role.code !== 'SUPER_ADMIN').map(role => <option value={role.id} key={role.id}>{role.code}</option>)}</select></label>
          <button className="accent" disabled={saving}>Grant access</button>
        </div>
      </form>
      <section className="panel register">
        <div className="register-head"><h2>Branch assignments</h2></div>
        <div className="table-scroll"><table>
          <thead><tr><th>Employee</th><th>Role</th><th>Action</th></tr></thead>
          <tbody>{data.assignments.map(item => <tr key={item.user_id + ':' + item.role_id}><td>{staff.get(item.user_id)}</td><td><span className="status-pill">{roles.get(item.role_id)}</span></td><td>{roles.get(item.role_id) !== 'SUPER_ADMIN' && <button disabled={saving} onClick={() => update(item.user_id, item.role_id, false)}>Revoke access</button>}</td></tr>)}</tbody>
        </table></div>
      </section>
      <section className="panel register">
        <div className="register-head"><h2>Access audit log</h2></div>
        <div className="table-scroll"><table>
          <thead><tr><th>Time (UTC)</th><th>Employee</th><th>Role</th><th>Changed by</th><th>Action</th></tr></thead>
          <tbody>{data.audit.map(item => <tr key={item.id}><td>{item.created_at.replace('T', ' ')}</td><td>{staff.get(item.employee_id)}</td><td>{roles.get(item.role_id)}</td><td>{staff.get(item.actor_id)}</td><td>{item.action}</td></tr>)}</tbody>
        </table></div>
        {!data.audit.length && <p className="empty">No access changes recorded.</p>}
      </section>
    </>}
  </>;
}
