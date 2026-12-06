import { test, expect } from '../../frontend/node_modules/@playwright/test/index.mjs';
import { randomUUID } from 'node:crypto';
import { execFileSync } from 'node:child_process';
import { fileURLToPath } from 'node:url';

const helper=fileURLToPath(new URL('./auth_ui_db.py',import.meta.url));
const disabled=process.env.VITANEX_LOCAL_RESET_DEMO!=='true';
const regPath='/api/auth/register/patient', resetPath='/api/auth/forgot-password/reset';
const oldPassword='UiOld!'+randomUUID(), newPassword='UiNew!'+randomUUID();
function db(action, options={}) {
  return JSON.parse(execFileSync(process.env.VITANEX_UI_PYTHON,[helper],{input:JSON.stringify({action,...options}),encoding:'utf8'}));
}
function fixture(overrides={}) {return {first_name:'Frontend',last_name:'Automation',date_of_birth:'1985-05-15',phone:'7325550101',email:`ui.${randomUUID()}@example.com`,password:oldPassword,confirm_password:oldPassword,...overrides};}
const regIds={first_name:'reg-first-name',last_name:'reg-last-name',date_of_birth:'reg-dob',phone:'reg-phone',email:'reg-email',password:'reg-password',confirm_password:'reg-confirm-password'};
const resetIds={account_id:'reset-account-id',first_name:'reset-first-name',last_name:'reset-last-name',email:'reset-email',date_of_birth:'reset-dob',new_password:'reset-password',confirm_password:'reset-confirm-password'};
async function fill(dialog,ids,data){for(const [key,id] of Object.entries(ids)){if(data[key]!==undefined&&data[key]!==null&&await dialog.locator('#'+id).count()) await dialog.locator('#'+id).fill(String(data[key]));}}
async function reg(page,data){await page.getByRole('button',{name:'Register Here'}).click();const d=page.getByRole('dialog',{name:'Patient Registration'});await expect(d).toBeVisible();await fill(d,regIds,data);return d;}
async function reset(page,role,data){await page.getByRole('button',{name:'Forgot Password?'}).click();const d=page.getByRole('dialog',{name:'Reset Password'});await expect(d).toBeVisible();await d.getByRole('button',{name:role==='PATIENT'?'Patient':'Clinician',exact:true}).click();await fill(d,resetIds,data);return d;}
async function post(page,path,button,status){const pending=page.waitForResponse(r=>new URL(r.url()).pathname===path&&r.request().method()==='POST');await button.click();const response=await pending;expect(response.status()).toBe(status);return response;}
async function create(page,data=fixture()){
  const expected=db('expected_clinician');expect(expected).toBeTruthy();
  const d=await reg(page,data);const response=await post(page,regPath,d.getByRole('button',{name:'Create Account'}),201);const result=await response.json();
  await expect(d).not.toBeVisible();await expect(page.getByRole('status')).toContainText('Account created successfully');await expect(page.locator('#login-email')).toHaveValue(data.email);await expect(page.locator('#login-password')).toHaveValue('');await expect(page.getByRole('button',{name:'Patient',exact:true})).toHaveAttribute('aria-pressed','true');
  const a=db('account',{email:data.email,password:data.password});expect(a).toMatchObject({role:'PATIENT',account_status:'ACTIVE',patient_id:result.patient_id,clinician_id:null,assigned_clinician_id:expected.clinician_id,patient_email:data.email,first_name:data.first_name,last_name:data.last_name,date_of_birth:data.date_of_birth,phone:data.phone||null,argon2:true,password_matches:true});expect(result.clinician_id).toBe(expected.clinician_id);return {...data,account_id:result.patient_id};
}
async function login(page,role,email,password,status=200){await page.getByRole('button',{name:role==='PATIENT'?'Patient':'Clinician',exact:true}).click();await page.locator('#login-email').fill(email);await page.locator('#login-password').fill(password);const res=await post(page,'/api/auth/login',page.getByRole('button',{name:'Sign In',exact:true}),status);if(status===200){await expect(page).toHaveURL(role==='PATIENT'? /\/patient\/dashboard$/ : /\/clinician$/); if(role==='PATIENT') await expect(page.getByRole('navigation',{name:'Patient navigation'})).toBeVisible(); else await expect(page.getByRole('heading',{name:'Clinical workspace'})).toBeVisible();const b=await res.json();expect(b.role).toBe(role);expect(b.access_token).toBeTruthy();return b;}await expect(page.getByRole('alert')).toContainText('Invalid email or password');}
async function logout(page){const menu=page.getByRole('button',{name:'Patient account options'});if(await menu.isVisible()) await menu.click();await page.getByRole('button',{name:'Sign out',exact:true}).click();await expect(page.getByRole('heading',{name:'Welcome to VitaNex'})).toBeVisible();}
async function blocked(page,d,path,button){let sent=0;const listener=r=>{if(new URL(r.url()).pathname===path&&r.method()==='POST')sent++;};page.on('request',listener);try{await button.click();await expect(d).toBeVisible();expect(sent).toBe(0);}finally{page.off('request',listener);}}
function resetData(profile){return {...profile,new_password:newPassword,confirm_password:newPassword};}

test.beforeAll(()=>{if(!/^vitanex_ui_test_[0-9a-f]{12}$/.test(process.env.VITANEX_UI_DB||'')||process.env.DB_NAME!==process.env.VITANEX_UI_DB)throw new Error('Use the Python runner to isolate database writes.');});
test.beforeEach(async({page})=>{await page.goto('/');await expect(page.getByRole('heading',{name:'Welcome to VitaNex'})).toBeVisible();});

test('REG-01–05 registration, assignment, account/profile, Argon2, login',async({page,request})=>{const p=await create(page);const b=await login(page,'PATIENT',p.email,p.password);expect(b.patient_id).toBe(p.account_id);const r=await request.get('/api/patients/me',{headers:{Authorization:`Bearer ${b.access_token}`}});expect(r.status()).toBe(200);expect(await r.json()).toMatchObject({patient_id:p.account_id,email:p.email});});
test('REG-06 duplicate patient email rejected without account change',async({page})=>{const p=await create(page);const before=db('account',{email:p.email});const d=await reg(page,p);await post(page,regPath,d.getByRole('button',{name:'Create Account'}),409);await expect(d.getByRole('alert')).toContainText('Email is already registered');expect(db('account',{email:p.email})).toEqual(before);});
test('REG-07 existing clinician email rejected',async({page})=>{const c=db('clinician',{password:oldPassword});const before=db('account',{email:c.email});const d=await reg(page,fixture({email:c.email}));await post(page,regPath,d.getByRole('button',{name:'Create Account'}),409);await expect(d.getByRole('alert')).toContainText('Email is already registered');expect(db('account',{email:c.email})).toEqual(before);});
for(const [title,changes,field] of [['REG-08 required first name',{first_name:''},'first_name'],['REG-09 invalid email',{email:'not-email'},'email'],['REG-10 future DOB',{date_of_birth:'2099-01-01'},'date_of_birth'],['REG-11 short password',{password:'short',confirm_password:'short'},'password']])test(title,async({page})=>{const d=await reg(page,fixture(changes));await blocked(page,d,regPath,d.getByRole('button',{name:'Create Account'}));expect(await d.locator('#'+regIds[field]).evaluate(e=>e.validity.valid)).toBe(false);});
test('REG-12 password mismatch',async({page})=>{const d=await reg(page,fixture({confirm_password:'Different!123'}));await blocked(page,d,regPath,d.getByRole('button',{name:'Create Account'}));await expect(d.getByRole('alert')).toContainText('Passwords do not match');});
test('REG-13 optional phone omitted',async({page})=>{await create(page,fixture({phone:''}));});
test('REG-14–15 visibility, close, Escape and modal state reset',async({page})=>{const d=await reg(page,fixture());await d.getByRole('button',{name:'Show password',exact:true}).click();await expect(d.locator('#reg-password')).toHaveAttribute('type','text');await d.getByRole('button',{name:'Hide password',exact:true}).click();await expect(d.locator('#reg-password')).toHaveAttribute('type','password');await d.getByRole('button',{name:'Close registration'}).click();await expect(d).not.toBeVisible();await page.getByRole('button',{name:'Register Here'}).click();await expect(d.locator('#reg-email')).toHaveValue('');await page.keyboard.press('Escape');await expect(d).not.toBeVisible();});
// A controlled delay passes through the real backend; count actual browser POSTs.
test('REG-16 duplicate submission prevention',async({page})=>{let count=0;await page.route('**'+regPath,async route=>{count++;await new Promise(r=>setTimeout(r,800));await route.continue();});const d=await reg(page,fixture());const b=d.getByRole('button',{name:'Create Account'});await b.click();await expect(d.getByRole('button',{name:'Creating Account...'})).toBeDisabled();await d.getByRole('button',{name:'Creating Account...'}).evaluate(el=>{el.click();el.click();});await expect(d).not.toBeVisible();expect(count).toBe(1);});
for(const [label,path,open,submit] of [['REG-17',regPath,async page=>reg(page,fixture()),'Create Account'],['RESET-12',resetPath,async page=>reset(page,'PATIENT',resetData({...fixture(),account_id:1})),'Reset Password']])test(label+' simulated gateway outage',async({page})=>{await page.route('**'+path,r=>r.fulfill({status:502,body:'Bad Gateway'}));const d=await open(page);await post(page,path,d.getByRole('button',{name:submit}),502);await expect(d.getByRole('alert')).toContainText('The service is temporarily unavailable');await expect(d.getByRole('button',{name:submit})).toBeEnabled();});

test('RESET-01 role inheritance, conditional DOB, role change clears fields, Escape',async({page})=>{await page.getByRole('button',{name:'Patient',exact:true}).click();await page.locator('#login-email').fill('ui@example.com');await page.getByRole('button',{name:'Forgot Password?'}).click();const d=page.getByRole('dialog',{name:'Reset Password'});await expect(d.locator('#reset-email')).toHaveValue('ui@example.com');await expect(d.locator('#reset-dob')).toBeVisible();await d.getByRole('button',{name:'Clinician'}).click();await expect(d.locator('#reset-dob')).toHaveCount(0);await expect(d.locator('#reset-email')).toHaveValue('');await expect(d.getByLabel('Clinician ID')).toBeVisible();await page.keyboard.press('Escape');await expect(d).not.toBeVisible();});
for(const role of ['PATIENT','CLINICIAN']){
  (disabled?test.skip:test)(`RESET-02/03 ${role} actual password reset, database hash and old/new login`,async({page,request})=>{test.skip(disabled,'Reset disabled mode');const p=role==='PATIENT'?await create(page):db('clinician',{password:oldPassword});const before=db('account',{email:p.email,password:oldPassword});expect(before.password_matches).toBe(true);const d=await reset(page,role,resetData(p));await post(page,resetPath,d.getByRole('button',{name:'Reset Password'}),200);await expect(d).not.toBeVisible();await expect(page.getByRole('status')).toContainText('Password reset successfully');await expect(page.locator('#login-email')).toHaveValue(p.email);await expect(page.locator('#login-password')).toHaveValue('');const after=db('account',{email:p.email,password:newPassword});expect(after.password_matches).toBe(true);expect(after.argon2).toBe(true);expect(after.hash_fingerprint).not.toBe(before.hash_fingerprint);expect(after.user_id).toBe(before.user_id);expect(after.account_status).toBe(before.account_status);await login(page,role,p.email,oldPassword,401);const b=await login(page,role,p.email,newPassword);expect(b[role.toLowerCase()+'_id']).toBe(p.account_id);const r=await request.get(`/api/${role.toLowerCase()}s/me`,{headers:{Authorization:`Bearer ${b.access_token}`}});expect(r.status()).toBe(200);});
  (disabled?test.skip:test)(`RESET-04 ${role} wrong identity rejected; account unchanged`,async({page})=>{test.skip(disabled,'Reset disabled mode');const p=role==='PATIENT'?await create(page):db('clinician',{password:oldPassword});const before=db('account',{email:p.email});const d=await reset(page,role,resetData({...p,last_name:p.last_name+'-wrong'}));await post(page,resetPath,d.getByRole('button',{name:'Reset Password'}),400);await expect(d.getByRole('alert')).toContainText('Account details could not be verified');expect(db('account',{email:p.email})).toEqual(before);});
  (!disabled?test.skip:test)(`RESET-13 ${role} disabled demo is rejected by backend`,async({page})=>{test.skip(!disabled,'Run with --reset-disabled');const p=role==='PATIENT'?await create(page):db('clinician',{password:oldPassword});const before=db('account',{email:p.email});const d=await reset(page,role,resetData(p));await post(page,resetPath,d.getByRole('button',{name:'Reset Password'}),403);await expect(d.getByRole('alert')).toContainText('Demo password reset is disabled');expect(db('account',{email:p.email})).toEqual(before);});
}
for(const [title,change,key] of [['RESET-05 invalid ID',{account_id:0},'account_id'],['RESET-06 missing DOB',{date_of_birth:''},'date_of_birth'],['RESET-07 future DOB',{date_of_birth:'2099-01-01'},'date_of_birth'],['RESET-08 malformed email',{email:'invalid'},'email'],['RESET-09 short password',{new_password:'short',confirm_password:'short'},'new_password']])test(title,async({page})=>{const d=await reset(page,'PATIENT',{...resetData({...fixture(),account_id:1}),...change});await blocked(page,d,resetPath,d.getByRole('button',{name:'Reset Password'}));expect(await d.locator('#'+resetIds[key]).evaluate(e=>e.validity.valid)).toBe(false);});
test('RESET-10 mismatch',async({page})=>{const d=await reset(page,'PATIENT',{...resetData({...fixture(),account_id:1}),confirm_password:'different'});await blocked(page,d,resetPath,d.getByRole('button',{name:'Reset Password'}));await expect(d.getByRole('alert')).toContainText('Passwords do not match');});
test('RESET-11 both password visibility buttons and close',async({page})=>{const d=await reset(page,'PATIENT',resetData({...fixture(),account_id:1}));for(const [label,id] of [['new password','reset-password'],['confirm password','reset-confirm-password']]){await d.getByRole('button',{name:'Show '+label,exact:true}).click();await expect(d.locator('#'+id)).toHaveAttribute('type','text');await d.getByRole('button',{name:'Hide '+label,exact:true}).click();await expect(d.locator('#'+id)).toHaveAttribute('type','password');}await d.getByRole('button',{name:'Close password recovery'}).click();await expect(d).not.toBeVisible();});

test('REG-18 phone length rejected by backend',async({page})=>{const p=fixture({phone:'1'.repeat(31)});const d=await reg(page,p);await post(page,regPath,d.getByRole('button',{name:'Create Account'}),422);await expect(d.getByRole('alert')).toBeVisible();expect(db('account',{email:p.email})).toBeNull();});
for(const [title,changes] of [['wrong DOB',{date_of_birth:'1985-05-16'}],['wrong ID',{account_id:9007199254740991}],['wrong email',{email:'unknown.'+randomUUID()+'@example.com'}]])(disabled?test.skip:test)('RESET-14 patient '+title,async({page})=>{test.skip(disabled,'Reset disabled mode');const p=await create(page);const before=db('account',{email:p.email});const d=await reset(page,'PATIENT',resetData({...p,...changes}));await post(page,resetPath,d.getByRole('button',{name:'Reset Password'}),400);await expect(d.getByRole('alert')).toContainText('Account details could not be verified');expect(db('account',{email:p.email})).toEqual(before);});
(disabled?test.skip:test)('RESET-15 duplicate submission prevention',async({page})=>{test.skip(disabled,'Reset disabled mode');const p=await create(page);let count=0;await page.route('**'+resetPath,async route=>{count++;await new Promise(r=>setTimeout(r,800));await route.continue();});const d=await reset(page,'PATIENT',resetData(p));await d.getByRole('button',{name:'Reset Password'}).click();const b=d.getByRole('button',{name:'Resetting Password...'});await expect(b).toBeDisabled();await b.evaluate(el=>{el.click();el.click();});await expect(d).not.toBeVisible();expect(count).toBe(1);expect(db('account',{email:p.email,password:newPassword}).password_matches).toBe(true);});

// Member 1 portal integration tests: real API, disposable database.
const sessionKey='vitanex.session.v1';
const nav=(page,name)=>page.getByRole('navigation',{name:'Patient navigation'}).getByRole('button',{name,exact:true});
async function patientLogin(page){const p=await create(page);const b=await login(page,'PATIENT',p.email,p.password);return {p,b};}
async function openProfile(page){await page.getByRole('button',{name:'Patient account options'}).click();await page.getByRole('button',{name:'My Profile',exact:true}).click();await expect(page.getByRole('heading',{name:'Personal information'})).toBeVisible();}
async function api(request,b,path,opts={}){return request.get('/api'+path,{...opts,headers:{Authorization:`Bearer ${b.access_token}`}});}
test('PORTAL-01 dashboard counts, identity, chart controls and empty state match API',async({page,request})=>{const {p,b}=await patientLogin(page);const r=await api(request,b,'/patients/me/dashboard');expect(r.status()).toBe(200);const d=await r.json();await expect(page.getByRole('heading',{name:'Your latest vitals'})).toBeVisible();await expect(page.locator('.pd-banner h1')).toContainText(p.first_name);for(const [label,count] of [['Pending follow-ups',d.followup_summary.open_count],['Unread notifications',d.notifications.unread_count]])await expect(page.locator('.pd-summary article').filter({hasText:label}).locator('.pd-stat')).toHaveText(String(count));await expect(page.locator('.pd-vitals article')).toHaveCount(3);await expect(page.getByText('No valid readings available',{exact:true})).toBeVisible();for(const period of ['24 hours','30 days','7 days']){await page.getByRole('button',{name:period,exact:true}).click();await expect(page.getByRole('button',{name:period,exact:true})).toHaveAttribute('aria-pressed','true');await expect(page.getByText('No valid readings available',{exact:true})).toBeVisible();}await page.getByLabel('Vital type').selectOption('1');await expect(page.getByText('No valid readings available',{exact:true})).toBeVisible();});
test('PORTAL-02 profile API values, cancel and phone persistence',async({page,request})=>{const {p,b}=await patientLogin(page);await openProfile(page);const r=await api(request,b,'/patients/me');expect(r.status()).toBe(200);const profile=await r.json();for(const [label,value] of [['Patient ID',profile.patient_id],['First name',profile.first_name],['Last name',profile.last_name],['Email address',profile.email],['Phone number',profile.phone],['Clinician ID',profile.clinician_id]])await expect(page.locator('.pd-detail').filter({has:page.getByText(label,{exact:true})}).locator('dd')).toHaveText(String(value));await page.getByRole('button',{name:'Edit contact information'}).click();await page.getByLabel('Phone number').fill('7325550199');await page.getByRole('button',{name:'Cancel',exact:true}).click();expect(db('account',{email:p.email}).phone).toBe(p.phone);await page.getByRole('button',{name:'Edit contact information'}).click();await page.getByLabel('Phone number').fill('7325550198');const response=page.waitForResponse(r=>new URL(r.url()).pathname==='/api/patients/me'&&r.request().method()==='PATCH');await page.getByRole('button',{name:'Save changes'}).click();expect((await response).status()).toBe(200);await expect(page.getByText('Contact information updated successfully.')).toBeVisible();expect(db('account',{email:p.email}).phone).toBe('7325550198');await page.reload();await expect(page.getByText('7325550198',{exact:true})).toBeVisible();});
test('PORTAL-03 notification empty, populated, filters, pagination, mark read and DB sync',async({page,request})=>{const {p,b}=await patientLogin(page);await nav(page,'Notifications').click();await expect(page.getByText('No notifications available',{exact:true})).toBeVisible();const tag='UI-'+randomUUID();const fixtures=db('seed_notifications',{patient_id:p.account_id,tag});await page.getByRole('button',{name:'Refresh',exact:true}).click();await expect(page.locator('.pd-unread-count')).toHaveText('21 unread');await expect(page.locator('.pd-notification-item')).toHaveCount(20);await page.getByRole('button',{name:'Next',exact:true}).click();await expect(page.getByText('Page 2',{exact:true})).toBeVisible();await expect(page.locator('.pd-notification-item')).toHaveCount(2);await page.getByRole('button',{name:'Unread',exact:true}).click();await expect(page.locator('.pd-notification-item')).toHaveCount(20);const row=page.locator('.pd-notification-item').first();const title=await row.locator('h3').textContent();const f=fixtures.find(x=>x.title===title.trim());expect(f).toBeTruthy();await row.getByRole('button',{name:'Mark as read'}).click();await expect(page.locator('.pd-unread-count')).toHaveText('20 unread');expect(db('notification_status',{id:f.notification_id})).toMatchObject({status:'READ'});await nav(page,'Home').click();await expect(page.locator('.pd-summary article').filter({hasText:'Unread notifications'}).locator('.pd-stat')).toHaveText('20');const list=await api(request,b,'/notifications?limit=100');expect(list.status()).toBe(200);const rows=await list.json();expect(rows.length).toBe(22);expect(rows.every(n=>['SENT','READ'].includes(n.status))).toBe(true);});
test('SESSION-01 restore, navigation history, protected routes and sign out',async({page})=>{await patientLogin(page);await openProfile(page);await page.reload();await expect(page.getByRole('heading',{name:'Personal information'})).toBeVisible();await nav(page,'Notifications').click();await page.goBack();await expect(page.getByRole('heading',{name:'My Profile'})).toBeVisible();await page.goto('/clinician');await expect(page).toHaveURL(/\/patient\/dashboard$/);await logout(page);expect(await page.evaluate(k=>sessionStorage.getItem(k),sessionKey)).toBeNull();await page.goto('/patient/profile');await expect(page).toHaveURL(/\/login$/);});
test('SESSION-02 tampered token rejected on reload',async({page})=>{await patientLogin(page);await page.evaluate(k=>{const s=JSON.parse(sessionStorage.getItem(k));const parts=s.access_token.split('.');parts[2]=(parts[2][0]==='A'?'B':'A')+parts[2].slice(1);s.access_token=parts.join('.');sessionStorage.setItem(k,JSON.stringify(s));},sessionKey);await page.reload();await expect(page).toHaveURL(/\/login$/);expect(await page.evaluate(k=>sessionStorage.getItem(k),sessionKey)).toBeNull();});
test('SESSION-03 expired token rejected on reload',async({page})=>{await patientLogin(page);await page.evaluate(k=>{const s=JSON.parse(sessionStorage.getItem(k));const parts=s.access_token.split('.');const c=JSON.parse(atob(parts[1].replace(/-/g,'+').replace(/_/g,'/')));c.exp=1;parts[1]=btoa(JSON.stringify(c));s.access_token=parts.join('.');sessionStorage.setItem(k,JSON.stringify(s));},sessionKey);await page.reload();await expect(page).toHaveURL(/\/login$/);});
test('SESSION-04 clinician restore and patient route denied',async({page,request})=>{const c=db('clinician',{password:oldPassword});const b=await login(page,'CLINICIAN',c.email,oldPassword);await page.reload();await expect(page.getByRole('heading',{name:'Clinical workspace'})).toBeVisible();await page.goto('/patient/profile');await expect(page).toHaveURL(/\/clinician$/);expect((await api(request,b,'/clinicians/me')).status()).toBe(200);const denied=await api(request,b,'/patients/me');expect(denied.status()).toBe(401);expect(await denied.json()).toEqual({detail:'Invalid or expired authentication token'});expect(denied.headers()['www-authenticate']).toBe('Bearer');expect((await api(request,b,'/clinicians/me')).status()).toBe(200);await logout(page);});
test('SESSION-05 API 401 signs out; 403 preserves session',async({page})=>{await patientLogin(page);await page.route('**/api/notifications?*',r=>r.fulfill({status:403,contentType:'application/json',body:JSON.stringify({detail:'Forbidden'})}));await nav(page,'Notifications').click();await expect(page.getByRole('alert')).toContainText('Forbidden');await expect(page).toHaveURL(/\/patient\/notifications$/);await page.unroute('**/api/notifications?*');await page.route('**/api/notifications?*',r=>r.fulfill({status:401,contentType:'application/json',body:JSON.stringify({detail:'Unauthorized'})}));await page.getByRole('button',{name:'Refresh',exact:true}).click();await expect(page).toHaveURL(/\/login$/);});

// Independent SQL snapshots are the oracle, not the dashboard response itself.
const iso=v=>v==null?null:new Date(v).toISOString();
const norm=(o,keys)=>Object.fromEntries(keys.map(k=>[k,k.endsWith('_at')?iso(o[k]):k==='numeric_value'&&o[k]!=null?Number(o[k]):o[k]]));
const vitalKeys=['reading_id','vital_type_id','numeric_value','recorded_at','source','quality_status','canonical_unit','vital_name','systolic','diastolic'];
const notifKeys=['notification_id','notification_type','priority','title','message','status','created_at','sent_at','read_at'];
const human=v=>v.replaceAll('_',' ').toLowerCase().replace(/^./,c=>c.toUpperCase());
const browserDate=(page,v)=>page.evaluate(v=>new Date(v.length===10?v+'T00:00:00':v).toLocaleDateString(undefined,{month:'short',day:'numeric',year:'numeric'}),v);
const browserStamp=(page,v)=>page.evaluate(v=>new Date(v).toLocaleDateString(undefined,{month:'short',day:'numeric',year:'numeric'})+' · '+new Date(v).toLocaleTimeString(undefined,{hour:'numeric',minute:'2-digit'}),v);
const notificationStamp=(page,v)=>page.evaluate(v=>new Date(v).toLocaleString(undefined,{month:'short',day:'numeric',year:'numeric',hour:'numeric',minute:'2-digit'}),v);
const vitalDisplay=v=>v.systolic!=null?`${v.systolic}/${v.diastolic} ${v.canonical_unit}`:`${Number(v.numeric_value)}${v.canonical_unit==='%'?'%':' '+(v.canonical_unit==='C'?'°C':v.canonical_unit)}`;
async function getJson(request,b,path){const r=await api(request,b,path);expect(r.status(),path).toBe(200);return r.json();}

test('DATA-01 populated dashboard: SQL → API → UI, seven trends and three time ranges',async({page,request})=>{
  test.setTimeout(120000);
  const p=await create(page);db('seed_dashboard',{patient_id:p.account_id});db('seed_notifications',{patient_id:p.account_id,tag:'Dashboard-'+randomUUID()});
  const s=db('snapshot',{patient_id:p.account_id}),b=await login(page,'PATIENT',p.email,p.password);
  const d=await getJson(request,b,'/patients/me/dashboard');
  expect(d.patient).toMatchObject({patient_id:s.profile.patient_id,first_name:s.profile.first_name,last_name:s.profile.last_name,clinician_id:s.profile.clinician_id});
  expect(d.latest_vitals).toHaveLength(7);
  for(let id=1;id<=7;id++){const v=s.vitals.find(r=>r.vital_type_id===id);expect(norm(d.latest_vitals.find(r=>r.vital_type_id===id),vitalKeys)).toEqual(norm(v,vitalKeys));}
  for(const [id,label] of [[3,'SpO₂'],[4,'Blood Glucose'],[5,'Temperature']]){const v=s.vitals.find(r=>r.vital_type_id===id),card=page.locator('.pd-vitals article').filter({hasText:label});await expect(card.locator('.pd-stat')).toHaveText(vitalDisplay(v));await expect(card).toContainText(await browserStamp(page,v.recorded_at));}
  const unread=s.notifications.filter(n=>n.status==='SENT').length;
  expect(d.followup_summary.open_count).toBe(s.followups.length);expect(d.notifications.unread_count).toBe(unread);
  for(const [label,n] of [['Pending follow-ups',s.followups.length],['Unread notifications',unread]])await expect(page.locator('.pd-summary article').filter({hasText:label}).locator('.pd-stat')).toHaveText(String(n));
  const f=s.followups[0],o=s.schedule[0];expect(d.open_followups[0].followup_id).toBe(f.followup_id);expect(d.next_scheduled_reading.occurrence_id).toBe(o.occurrence_id);
  await expect(page.locator('.pd-actions article').first()).toContainText(f.description);await expect(page.locator('.pd-actions article').first()).toContainText(await browserDate(page,f.due_at));await expect(page.locator('.pd-actions article').last()).toContainText('SpO₂ measurement');await expect(page.locator('.pd-actions article').last()).toContainText(await browserStamp(page,o.due_at));
  expect(d.recent_readings.map(r=>r.reading_id)).toEqual(s.vitals.slice(0,5).map(r=>r.reading_id));
  expect(d.notifications.recent.map(n=>n.notification_id)).toEqual(s.notifications.slice(0,5).map(n=>n.notification_id));
  const activity=[...s.vitals.slice(0,5).map(r=>({at:r.recorded_at,title:(r.vital_type_id===3?'SpO₂':human(r.vital_name))+' reading received'})),...s.notifications.slice(0,5).map(n=>({at:n.sent_at,title:n.title})),...s.followups.slice(0,5).map(f=>({at:f.assigned_at,title:'Follow-up assigned'}))].sort((a,b)=>new Date(b.at)-new Date(a.at)).slice(0,3);
  await expect(page.locator('.pd-activity h3')).toHaveText(activity.map(a=>a.title));
  for(let id=1;id<=7;id++){
    await page.getByLabel('Vital type').selectOption(String(id));
    for(const [hours,label] of [[24,'24 hours'],[168,'7 days'],[720,'30 days']]){
      const rows=s.vitals.filter(r=>r.vital_type_id===id&&r.quality_status==='VALID');const end=new Date(rows[0].recorded_at),start=new Date(+end-hours*3600000);const expected=rows.filter(r=>new Date(r.recorded_at)>=start);
      const history=await getJson(request,b,`/patients/me/vitals?vital_type_id=${id}&limit=100&recorded_from=${encodeURIComponent(start.toISOString())}&recorded_to=${encodeURIComponent(new Date(+end+1).toISOString())}`);
      expect(history.items.map(r=>norm(r,vitalKeys))).toEqual(expected.map(r=>norm(r,vitalKeys)));
      await page.getByRole('button',{name:label,exact:true}).click();
      await expect(page.locator('.pd-dates')).toContainText(await browserStamp(page,start.toISOString()));
      await expect(page.locator('.pd-dates')).toContainText(await browserStamp(page,end.toISOString()));
      await expect(page.getByText('Latest valid reading: '+vitalDisplay(rows[0]),{exact:true})).toBeVisible();
      await expect(page.locator('.pd-chart .recharts-line-dot')).toHaveCount(expected.length*(id===1?2:1));
    }
  }
});

test('DATA-02 full profile SQL/API/UI and protected update rejection',async({page,request})=>{
 const {p,b}=await patientLogin(page);await openProfile(page);const s=db('snapshot',{patient_id:p.account_id}).profile;const a=await getJson(request,b,'/patients/me');
 for(const k of Object.keys(a))expect(k.endsWith('_at')?iso(a[k]):a[k]).toEqual(k.endsWith('_at')?iso(s[k]):s[k]);
 for(const [label,value] of [['Patient ID',s.patient_id],['First name',s.first_name],['Last name',s.last_name],['Date of birth',await browserDate(page,s.date_of_birth)],['Account status',s.account_status],['Member since',await browserDate(page,s.created_at)],['Email address',s.email],['Phone number',s.phone],['Clinician ID',s.clinician_id],['Clinician name',s.clinician_first_name+' '+s.clinician_last_name],['Specialty',s.clinician_specialty]])await expect(page.locator('.pd-detail').filter({has:page.getByText(label,{exact:true})}).locator('dd')).toHaveText(value==null||value===''?'Not provided':String(value));
 await page.getByRole('button',{name:'Edit contact information'}).click();await page.getByLabel('Email address').fill('changed.'+randomUUID()+'@example.com');await page.getByLabel('Current password').fill(p.password);await page.getByRole('button',{name:'Save changes'}).click();await expect(page.getByRole('alert')).toContainText('Demo email change is disabled');await page.getByRole('button',{name:'Cancel',exact:true}).click();
 const r=await request.patch('/api/patients/me',{headers:{Authorization:`Bearer ${b.access_token}`},data:{first_name:'Forbidden'}});expect(r.status()).toBe(422);expect(db('snapshot',{patient_id:p.account_id}).profile).toEqual(s);
});

test('DATA-03 notification fields, order, recipient isolation and RLS',async({page,request})=>{
 const other=await create(page);db('seed_dashboard',{patient_id:other.account_id});const foreign=db('seed_notifications',{patient_id:other.account_id,tag:'Foreign-'+randomUUID()});
 const p=await create(page);db('seed_notifications',{patient_id:p.account_id,tag:'Own-'+randomUUID()});const b=await login(page,'PATIENT',p.email,p.password);const s=db('snapshot',{patient_id:p.account_id});
 expect(db('rls_isolation',{patient_id:p.account_id,other_id:other.account_id})).toEqual({patient:0,vital_reading:0,notification:0});
 const rows=await getJson(request,b,'/notifications?limit=100');expect(rows.map(n=>norm(n,notifKeys))).toEqual(s.notifications.map(n=>norm(n,notifKeys)));
 const denied=await request.patch(`/api/my/notifications/${foreign[0].notification_id}/read`,{headers:{Authorization:`Bearer ${b.access_token}`}});expect(denied.status()).toBe(404);expect(db('notification_status',{id:foreign[0].notification_id}).status).toBe('SENT');
 expect((await getJson(request,b,'/patients/me/vitals')).items).toEqual([]);
 await nav(page,'Notifications').click();
 for(let offset=0;offset<rows.length;offset+=20){const expected=s.notifications.slice(offset,offset+20);await expect(page.locator('.pd-notification-item h3')).toHaveText(expected.map(n=>n.title));for(let i=0;i<expected.length;i++){const n=expected[i],row=page.locator('.pd-notification-item').nth(i);await expect(row).toContainText(n.message);await expect(row).toContainText(human(n.notification_type));await expect(row).toContainText('Priority: '+human(n.priority));await expect(row).toContainText(await notificationStamp(page,n.sent_at));await expect(row.locator('.pd-status')).toHaveText(n.status==='SENT'?'Unread':'Read');}if(offset+20<rows.length)await page.getByRole('button',{name:'Next',exact:true}).click();}
});

test('DATA-04 responsive patient pages stay within viewport',async({page})=>{
 await patientLogin(page);
 for(const width of [768,390]){
   await page.setViewportSize({width,height:844});
   for(const [path,heading] of [['/patient/dashboard','Your latest vitals'],['/patient/profile','Personal information'],['/patient/notifications','Recent notifications']]){
     await page.goto(path);await expect(page.getByRole('heading',{name:heading,exact:true})).toBeVisible();
     const sizes=await page.evaluate(()=>({actual:document.documentElement.scrollWidth,viewport:document.documentElement.clientWidth}));expect(sizes.actual,`${path} at ${width}px`).toBeLessThanOrEqual(sizes.viewport+1);
   }
 }
});

// Integrated patient portal: real browser submissions, real HTTP and independent SQL.
const localMinute = (offset) => {const d=new Date(Date.now()+offset*60000); d.setMinutes(d.getMinutes()-d.getTimezoneOffset()); return d.toISOString().slice(0,16);};
async function portalOpen(page,name,heading){await nav(page,name).click();await expect(page.getByRole('heading',{name:heading,exact:true})).toBeVisible();await expect(page.locator('.pd-portal-footer')).toBeVisible();}
// Match the Field's visible caption, not the implicit label's combined text.
function entryField(page,label){return page.locator('form label.vp-field').filter({has:page.locator('span').filter({hasText:new RegExp('^'+label.replace(/[.*+?^${}()|[\]\\]/g,'\\$&')+'$')})});}
async function selectEntry(page,label,value){const select=entryField(page,label).locator('select');await expect(select).toHaveCount(1,{timeout:10000});await select.selectOption(String(value),{timeout:10000});await expect(select).toHaveValue(String(value));}
async function selectMeasurement(page,id){await selectEntry(page,'Measurement type',id);}
const portalCases=[
 {id:1,fields:{'Systolic (mmHg)':'123','Diastolic (mmHg)':'79'}, expected:{systolic:123,diastolic:79}, display:'123/79 mmHg'},
 {id:2,numeric:'83.25'}, {id:3,numeric:'100'}, {id:4,numeric:'109.5'},
 {id:4,raw:'HI'}, {id:4,raw:'LO'}, {id:5,numeric:'36.65'}, {id:6,numeric:'71.5'}, {id:7,numeric:'17'},
 {id:8,fields:{'Total steps':'4321'},expected:{total_steps:4321,completeness_status:'COMPLETE'},display:'4321 steps'},
 {id:9,fields:{},expected:{duration_minutes:420},display:'420 minutes'}
];
for(const [index,c] of portalCases.entries()) test(`M2-VITAL-${index+1} type ${c.id}${c.raw?' '+c.raw:''}: UI → POST → SQL → history and detail`,async({page,request})=>{
 test.setTimeout(90000);
 const {p,b}=await patientLogin(page);
 await portalOpen(page,'Add Reading','Add a reading'); await selectMeasurement(page,c.id);
 for(const [label,value] of Object.entries(c.fields||{})) await page.getByLabel(label,{exact:true}).fill(value);
 if(c.numeric) await page.locator('form input[type=number]').fill(c.numeric);
 if(c.raw){await selectEntry(page,'Glucose reading format','RAW');await selectEntry(page,'Device display',c.raw);}
 if(c.id===9){await page.getByLabel('Sleep start',{exact:true}).fill(localMinute(-480));await page.getByLabel('Sleep end',{exact:true}).fill(localMinute(-60));}
 await page.getByLabel('Measured at',{exact:true}).fill(localMinute(-5));
 const response=await post(page,'/api/patients/me/vitals',page.getByRole('button',{name:'Submit reading',exact:true}),201);
 const id=(await response.json()).reading_id;
 await expect(page.locator('.vp-success')).toContainText('Vital reading created successfully');
 const sql=db('portal_reading',{id});expect(sql).toMatchObject({patient_id:p.account_id,vital_type_id:c.id,source:'MANUAL',quality_status:'VALID',...c.expected});
 if(c.numeric)expect(Number(sql.numeric_value)).toBe(Number(c.numeric));
 if(c.raw)expect(sql).toMatchObject({raw_value:c.raw,numeric_value:null});
 expect(new Date(sql.received_at).getTime()).toBeGreaterThanOrEqual(new Date(sql.recorded_at).getTime());
 const detail=await getJson(request,b,`/patients/me/vitals/${id}`);
 for(const key of ['reading_id','vital_type_id','source','quality_status','raw_value','systolic','diastolic','total_steps','duration_minutes','completeness_status'])expect(detail[key]??null,key).toEqual(sql[key]??null);
 if(c.numeric)expect(Number(detail.numeric_value)).toBe(Number(sql.numeric_value));
 expect(iso(detail.received_at)).toBe(iso(sql.received_at));expect(iso(detail.recorded_at)).toBe(iso(sql.recorded_at));
 if(c.id<=7&&!c.raw){const dash=await getJson(request,b,'/patients/me/dashboard');expect(dash.latest_vitals.find(x=>x.vital_type_id===c.id)?.reading_id).toBe(id);}
 const history=await getJson(request,b,`/patients/me/vitals?vital_type_id=${c.id}`);expect(history.items.map(x=>x.reading_id)).toEqual([id]);
 await portalOpen(page,'History','Reading history');await page.locator('#history-vital-type').selectOption(String(c.id));
 const row=page.locator('.vp-history-table tbody tr');await expect(row).toHaveCount(1);await expect(row).toContainText(detail.vital_name);
 const display=c.display||`${detail.raw_value??detail.numeric_value} ${detail.canonical_unit}`;
 await expect(row).toContainText(display);await row.getByRole('button').click();
 const section=page.locator('section').filter({has:page.getByRole('heading',{name:'Reading details',exact:true})});await expect(section).toContainText(display);
 await section.getByRole('button',{name:'Close details'}).click();await expect(page.getByRole('heading',{name:'Reading details'})).toHaveCount(0);
});

test('M2-PORTAL-01 empty states and API empty responses',async({page,request})=>{
 const {b}=await patientLogin(page);
 await portalOpen(page,'History','Reading history');await expect(page.getByText('No readings found for the selected filters.')).toBeVisible();
 await portalOpen(page,'My Plan','My monitoring plan');await expect(page.getByText(/You do not currently have an active monitoring plan/)).toBeVisible();
 await portalOpen(page,'Devices','My devices');await expect(page.getByText('No monitoring devices have been assigned to you.')).toBeVisible();
 expect((await getJson(request,b,'/patients/me/vitals')).items).toEqual([]);expect(await getJson(request,b,'/patients/me/devices')).toEqual([]);expect((await api(request,b,'/patients/me/monitoring-plan')).status()).toBe(404);
});

test('M2-PORTAL-02 plan/schedule, device events, history pagination and expired plan: SQL → API → UI',async({page,request})=>{
 test.setTimeout(90000);const {p,b}=await patientLogin(page);const f=db('portal_fixture',{patient_id:p.account_id,tag:'Portal-'+randomUUID()});const s=db('portal_snapshot',{patient_id:p.account_id});
 const plan=await getJson(request,b,'/patients/me/monitoring-plan');expect(plan.plan_id).toBe(f.plan_id);expect(plan.start_date).toBe(s.plans[0].start_date);expect(plan.end_date).toBe(s.plans[0].end_date);
 const schedules=await getJson(request,b,'/patients/me/monitoring-schedules');expect(schedules.map(x=>x.schedule_id)).toEqual(s.schedules.map(x=>x.schedule_id));
 await portalOpen(page,'My Plan','My monitoring plan');await expect(page.locator('.vp-monitoring-table tbody tr')).toHaveCount(1);await expect(page.locator('.vp-monitoring-table tbody tr')).toContainText(/SpO|Oxygen/i);
 db('expire_plan',{patient_id:p.account_id});await page.reload();await expect(page.getByText('Plan ended',{exact:true})).toBeVisible();
 const devices=await getJson(request,b,'/patients/me/devices');expect(devices).toHaveLength(1);expect(devices[0]).toMatchObject({device_id:f.device_id,device_identifier:f.tag,battery_level:87});
 await portalOpen(page,'Devices','My devices');await page.locator('.vp-device-card').filter({hasText:f.tag}).click();await expect(page.getByRole('heading',{name:'Device status history'})).toBeVisible();await expect(page.locator('.vp-device-history').getByText('Device ID: '+f.tag,{exact:true})).toBeVisible();
 const events=await getJson(request,b,`/patients/me/devices/${f.device_id}/status-history?limit=100`);expect(events.map(x=>x.device_event_id)).toEqual(s.events.map(x=>x.device_event_id));
 await expect(page.locator('.vp-device-history-table tbody tr')).toHaveCount(50);await page.getByRole('button',{name:'Next →'}).click();await expect(page.locator('.vp-device-history-table tbody tr')).toHaveCount(3);await page.getByRole('button',{name:'← Previous'}).click();await expect(page.locator('.vp-device-history-table tbody tr')).toHaveCount(50);
 await portalOpen(page,'History','Reading history');const first=await getJson(request,b,'/patients/me/vitals?limit=50');expect(first.items.map(x=>x.reading_id)).toEqual(s.readings.slice(0,50).map(x=>x.reading_id));expect(first.has_more).toBe(true);
 const second=await getJson(request,b,`/patients/me/vitals?limit=50&cursor=${encodeURIComponent(first.next_cursor)}`);expect(second.items.map(x=>x.reading_id)).toEqual(s.readings.slice(50).map(x=>x.reading_id));expect(second.has_more).toBe(false);
 await expect(page.locator('.vp-history-table tbody tr')).toHaveCount(50);await page.getByRole('button',{name:'Next →'}).click();await expect(page.locator('.vp-history-table tbody tr')).toHaveCount(3);await page.getByRole('button',{name:'← Previous'}).click();await expect(page.locator('.vp-history-table tbody tr')).toHaveCount(50);
});

test('M2-PORTAL-03 device submission, context, invalid input and isolation',async({page,request})=>{
 test.setTimeout(90000);const other=await create(page);const foreign=db('portal_fixture',{patient_id:other.account_id,tag:'Foreign-'+randomUUID()});const {p,b}=await patientLogin(page);const f=db('portal_fixture',{patient_id:p.account_id,tag:'Own-'+randomUUID()});
 await portalOpen(page,'Add Reading','Add a reading');await selectMeasurement(page,3);await selectEntry(page,'Reading source','DEVICE');await selectEntry(page,'Select device',String(f.device_id));await page.locator('form input[type=number]').fill('98.5');
 const res=await post(page,'/api/patients/me/vitals',page.getByRole('button',{name:'Submit reading'}),201);const id=(await res.json()).reading_id;expect(db('portal_reading',{id})).toMatchObject({patient_id:p.account_id,device_id:f.device_id,source:'DEVICE'});
 await selectMeasurement(page,1);await selectEntry(page,'Reading source','MANUAL');await page.getByLabel('Systolic (mmHg)').fill('70');await page.getByLabel('Diastolic (mmHg)').fill('80');const before=db('portal_snapshot',{patient_id:p.account_id}).readings;await page.getByRole('button',{name:'Submit reading'}).click();await expect(page.getByRole('alert')).toContainText('Systolic pressure must be greater');expect(db('portal_snapshot',{patient_id:p.account_id}).readings).toEqual(before);
 await page.getByLabel('Systolic (mmHg)').fill('124');await page.getByLabel('Diastolic (mmHg)').fill('82');await selectEntry(page,'Posture','SEATED');const bp=await post(page,'/api/patients/me/vitals',page.getByRole('button',{name:'Submit reading'}),201);expect(db('portal_reading',{id:(await bp.json()).reading_id}).contexts).toEqual([{context_type:'POSTURE',context_value:'SEATED'}]);
 const headers={Authorization:`Bearer ${b.access_token}`};const payload={vital_type_id:3,numeric_value:98,recorded_at:new Date(Date.now()-60000).toISOString(),source:'DEVICE',device_id:foreign.device_id};const snapshot=db('portal_snapshot',{patient_id:p.account_id}).readings;
 for(const [body,status] of [[payload,404],[{...payload,numeric_value:101},422]])expect((await request.post('/api/patients/me/vitals',{headers,data:body})).status()).toBe(status);
 expect(db('portal_snapshot',{patient_id:p.account_id}).readings).toEqual(snapshot);expect((await api(request,b,`/patients/me/devices/${foreign.device_id}/status-history`)).status()).toBe(404);expect((await api(request,b,`/patients/me/vitals/${db('portal_snapshot',{patient_id:other.account_id}).readings[0].reading_id}`)).status()).toBe(404);
 for(const path of ['/patients/me/vitals','/patients/me/devices','/patients/me/monitoring-plan','/patients/me/monitoring-schedules'])expect((await request.get('/api'+path)).status()).toBe(401);
 expect((await api(request,b,'/patients/me/vitals?limit=0')).status()).toBe(422);expect((await api(request,b,'/patients/me/vitals?cursor=bad')).status()).toBe(422);
});

test('M3-SMOKE-01 existing patient follow-up page and API read-only access',async({page,request})=>{
 const {p,b}=await patientLogin(page);const f=db('portal_fixture',{patient_id:p.account_id,tag:'Care-'+randomUUID()});await portalOpen(page,'My Follow-ups','My care updates');await expect(page.getByText(f.tag,{exact:true})).toBeVisible();const follow=await getJson(request,b,'/my/follow-ups');const item=follow.find(x=>x.description===f.tag);expect(item).toBeTruthy();expect(item.status).toBe('OPEN');const r=await request.patch(`/api/follow-ups/${item.followup_id}`,{headers:{Authorization:`Bearer ${b.access_token}`},data:{status:'COMPLETED'}});expect(r.status()).toBe(401);
});
