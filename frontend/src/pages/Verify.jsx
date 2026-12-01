import React, { useEffect, useState } from "react";
import { api } from "../api";

export default function Verify() {
  const [rows, setRows] = useState([]);
  const [ledger, setLedger] = useState([]);
  const [sum, setSum] = useState(null);
  const [err, setErr] = useState("");
  const load = () =>
    Promise.all([api("/核读廊"), api("/核读廊/摘要"), api("/核读廊/步号账")])
      .then(([r, s, l]) => { setRows(r); setSum(s); setLedger(l); })
      .catch((e) => setErr(String(e.message || e)));
  useEffect(() => { load(); }, []);
  return (
    <div className="panel">
      <h2>核读廊</h2>
      {sum && (
        <div className="stats">
          {Object.entries(sum).map(([k, v]) => (
            <div className="stat" key={k}><span>{k}</span><b>{v}</b></div>
          ))}
        </div>
      )}
      {err && <div className="err">{err}</div>}
      <h3>步号账（按会话）</h3>
      <table>
        <thead>
          <tr><th>设备</th><th>会话</th><th>会话状态</th><th>本会话步数</th><th>首步步号</th><th>末步步号</th></tr>
        </thead>
        <tbody>
          {ledger.map((r) => (
            <tr key={r.session_id}>
              <td className="mono">{r.device_id}</td>
              <td className="mono">{r.session_id}</td>
              <td><span className="pill">{r.session_status}</span></td>
              <td className="mono">{r.step_count}</td>
              <td className="mono">{r.first_step_no === null ? "—" : r.first_step_no}</td>
              <td className="mono">{r.last_step_no === null ? "—" : r.last_step_no}</td>
            </tr>
          ))}
        </tbody>
      </table>
      <h3>投影</h3>
      <table>
        <thead><tr><th>编号</th><th>种类</th><th>引用</th><th>投影</th><th>时间</th></tr></thead>
        <tbody>
          {rows.map((r) => (
            <tr key={r.id}>
              <td className="mono">{r.id}</td>
              <td>{r.kind}</td>
              <td className="mono">{r.ref_id}</td>
              <td>{r.projection}</td>
              <td className="mono">{r.at}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}
