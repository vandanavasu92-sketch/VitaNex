
import React, { useEffect, useState } from 'react';
import { NavLink, useLocation } from 'react-router-dom';
import {
  LayoutDashboard,
  Users,
  ClipboardList,
  BellRing,
  FileText,
  CalendarCheck,
  Bell,
  LogOut,
  Menu,
  X,
  UserRound,
} from 'lucide-react';

import { clinicalApi } from '../shared/clinicalApi';
import './clinician.css';

const navigation = [
  {
    label: 'Clinical Overview',
    path: '/clinician',
    icon: LayoutDashboard,
  },
  {
    label: 'Assigned Patients',
    path: '/clinician/patients',
    icon: Users,
  },
  {
    label: 'Monitoring Plans',
    path: '/clinician/monitoring-plans',
    icon: ClipboardList,
  },
  {
    label: 'Alerts',
    path: '/clinician/alerts',
    icon: BellRing,
  },
  {
    label: 'Reviews & Notes',
    path: '/clinician/reviews',
    icon: FileText,
  },
  {
    label: 'Follow-ups',
    path: '/clinician/follow-ups',
    icon: CalendarCheck,
  },
  {
    label: 'Notifications',
    path: '/clinician/notifications',
    icon: Bell,
  },
];

export default function ClinicianPortal({
  token,
  onSignOut,
  children,
  logo,
}) {
  const location = useLocation();

  const [clinician, setClinician] = useState(null);
  const [mobileOpen, setMobileOpen] = useState(false);

  useEffect(() => {
    let active = true;

    setClinician(null);

    clinicalApi.clinicianProfile(token)
      .then(data => {
        if (active) {
          setClinician(data);
        }
      })
      .catch(() => {
        if (active) {
          setClinician(null);
        }
      });

    return () => {
      active = false;
    };
  }, [token]);

  useEffect(() => {
    setMobileOpen(false);
    window.scrollTo(0, 0);
  }, [location.pathname]);

  useEffect(() => {
    function handleEscape(event) {
      if (event.key === 'Escape') {
        setMobileOpen(false);
      }
    }

    window.addEventListener('keydown', handleEscape);

    return () => {
      window.removeEventListener('keydown', handleEscape);
    };
  }, []);

  const fullName = [
    clinician?.first_name,
    clinician?.last_name,
  ].filter(Boolean).join(' ');

  const initials = [
    clinician?.first_name?.[0],
    clinician?.last_name?.[0],
  ].filter(Boolean).join('').toUpperCase();

  const activePage = [...navigation]
    .sort((a, b) => b.path.length - a.path.length)
    .find(item =>
      location.pathname === item.path ||
      location.pathname.startsWith(`${item.path}/`)
    );

  return (
    <div className="cp-shell">

      <header className="cp-topbar">

        <div className="cp-brand">

          <button
            type="button"
            className="cp-menu-button"
            aria-label={mobileOpen ? 'Close navigation' : 'Open navigation'}
            aria-expanded={mobileOpen}
            aria-controls="cp-navigation"
            onClick={() => setMobileOpen(value => !value)}
          >
            {mobileOpen ? <X size={22} /> : <Menu size={22} />}
          </button>

          {logo && (
            <img
              className="cp-logo"
              src={logo}
              alt=""
            />
          )}

          <div className="cp-brand-text">
            <strong>VitaNex</strong>
            <span>Clinician Portal</span>
          </div>

        </div>

        <div className="cp-topbar-actions">

          <NavLink
            to="/clinician/notifications"
            className="cp-icon-button"
            aria-label="Notifications"
          >
            <Bell size={21} />
          </NavLink>

          <div className="cp-profile">

            <div className="cp-avatar">
              {initials || <UserRound size={20} />}
            </div>

            <div className="cp-profile-text">
              <strong>{fullName || 'Clinician'}</strong>
              <span>{clinician?.specialty || 'Clinical workspace'}</span>
            </div>

          </div>

        </div>

      </header>

      <div className="cp-body">

        {mobileOpen && (
          <button
            type="button"
            className="cp-overlay"
            aria-label="Close navigation"
            onClick={() => setMobileOpen(false)}
          />
        )}

        <aside
          className={`cp-sidebar ${mobileOpen ? 'cp-sidebar-open' : ''}`}
          id="cp-navigation"
        >


          <div className="cp-sidebar-brand">
            {logo && (
              <img className="cp-logo" src={logo} alt="" />
            )}
            <div className="cp-brand-text">
              <strong>VitaNex</strong>
              <span>Clinical Workspace</span>
            </div>
          </div>

          <div className="cp-sidebar-heading">
            WORKSPACE
          </div>

          <nav aria-label="Clinician navigation">

            {navigation.map(item => {
              const Icon = item.icon;

              return (
                <NavLink
                  key={item.path}
                  to={item.path}
                  end={item.path === '/clinician'}
                  className={({ isActive }) =>
                    `cp-nav-link${isActive ? ' cp-nav-active' : ''}`
                  }
                  onClick={() => setMobileOpen(false)}
                >
                  <Icon size={20} strokeWidth={1.8} />
                  <span>{item.label}</span>
                </NavLink>
              );
            })}

          </nav>

          <div className="cp-sidebar-bottom">

            <button
              type="button"
              className="cp-signout"
              onClick={onSignOut}
            >
              <LogOut size={20} strokeWidth={1.8} />
              <span>Sign out</span>
            </button>

          </div>

        </aside>

        <main className="cp-main">

          <div className="cp-breadcrumb">
            <span>Clinician Portal</span>
            <span aria-hidden="true">/</span>
            <strong>
              {activePage?.label || 'Clinical Workspace'}
            </strong>
          </div>

          <div className="cp-page-content">
            {children}
          </div>

          <footer className="cp-footer">
            VitaNex · Remote Patient Monitoring
            <span>
              Demonstration platform — not for emergency care.
            </span>
          </footer>

        </main>

      </div>

    </div>
  );
}
