import {useEffect,useState} from 'react';
import { notificationMessage, readableLabel } from '../shared/clinicalPresentation.js';
import { NotificationPriority } from '../shared/StatusBadge.jsx';
import {patientApi} from '../shared/patientApi.js';
const PAGE_SIZE=20;
const stamp=v=>v?new Date(v).toLocaleString(undefined,{month:'short',day:'numeric',year:'numeric',hour:'numeric',minute:'2-digit'}):'—';
export default function PatientNotifications({token}) {
  const [unread,setUnread]=useState(false), [offset,setOffset]=useState(0), [revision,setRevision]=useState(0);
  const [items,setItems]=useState(null), [more,setMore]=useState(false), [count,setCount]=useState(null);
  const [error,setError]=useState(''), [countError,setCountError]=useState(''), [pending,setPending]=useState(null), [notice,setNotice]=useState('');
  useEffect(()=>{
    const ctrl=new AbortController();setItems(null);setMore(false);setError('');setCount(null);setCountError('');
    patientApi.notifications(token,{unread_only:String(unread),limit:PAGE_SIZE+1,offset},ctrl.signal).then(rows=>{if(!ctrl.signal.aborted){setItems(rows.slice(0,PAGE_SIZE));setMore(rows.length>PAGE_SIZE);}}).catch(e=>{if(!ctrl.signal.aborted)setError(e.message);});
    patientApi.dashboard(token,ctrl.signal).then(d=>{if(!ctrl.signal.aborted)setCount(d.notifications.unread_count);}).catch(()=>{if(!ctrl.signal.aborted)setCountError('Unread count unavailable.');});
    return ()=>ctrl.abort();
  },[token,unread,offset,revision]);
  function filter(next){if(next===unread)return;setItems(null);setUnread(next);setOffset(0);setNotice('');}
  async function mark(id){if(pending!==null)return;setPending(id);setError('');setNotice('');try{await patientApi.markNotificationRead(token,id);setNotice('Notification marked as read.');setOffset(0);setRevision(r=>r+1);}catch(e){setError(e.message);}finally{setPending(null);}}
  return <main className="pd-content pd-subpage">
    <header className="pd-page-heading"><h1>Notifications</h1><p>Your reminders and device updates.</p></header>
    <section className="pd-card pd-notification-panel"><div className="pd-page-toolbar"><h2>Recent notifications</h2><span className="pd-unread-count">{count===null?(countError||'Loading unread count…'):`${count} unread`}</span></div>
      <div className="pd-page-toolbar pd-notification-controls"><div className="pd-periods" role="group" aria-label="Notification filter"><button aria-pressed={!unread} disabled={pending!==null} onClick={()=>filter(false)}>All</button><button aria-pressed={unread} disabled={pending!==null} onClick={()=>filter(true)}>Unread</button></div><button disabled={pending!==null} onClick={()=>{setNotice('');setRevision(r=>r+1);}}>Refresh</button></div>
      {notice && <p role="status">{notice}</p>}{error && <div role="alert" className="pd-feedback pd-feedback-error">{error} <button disabled={pending!==null} onClick={()=>setRevision(r=>r+1)}>Retry</button></div>}
      {items===null ? (!error && <p role="status">Loading notifications…</p>) : items.length===0 ? <p>{unread?'No unread notifications':'No notifications available'}</p> : <div className="pd-notification-list">{items.map(n=><article key={n.notification_id} className={`pd-notification-item${n.status==='SENT'?' pd-unread':''}`}>
        <h3>{n.title}</h3>
        <p>{notificationMessage(n, stamp)}</p><div className="pd-notification-meta"><span>{readableLabel(n.notification_type)}</span><NotificationPriority priority={n.priority}>{readableLabel(n.priority)}</NotificationPriority><span>{stamp(n.sent_at)}</span></div>
        <div className="pd-notification-actions"><span className="pd-status" data-unread={n.status==='SENT'}>{n.status==='SENT'?'Unread':'Read'}</span>{n.status==='SENT' ? <button disabled={pending!==null} onClick={()=>mark(n.notification_id)}>{pending===n.notification_id?'Marking…':'Mark as read'}</button> : n.read_at && <p className="pd-read-date">Read · {stamp(n.read_at)}</p>}</div>
      </article>)}</div>}
      {items!==null && (offset>0||more) && <div className="pd-page-toolbar pd-pagination"><button disabled={offset===0||pending!==null} onClick={()=>setOffset(o=>Math.max(0,o-PAGE_SIZE))}>Previous</button><span>Page {offset/PAGE_SIZE+1}</span><button disabled={!more||pending!==null} onClick={()=>setOffset(o=>o+PAGE_SIZE)}>Next</button></div>}
    </section>
  </main>;
}
