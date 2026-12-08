
import { useState } from 'react';

import {
  ShieldPlus,
  UserRound,
  Mail,
  LockKeyhole,
  Eye,
  EyeOff,
  ArrowRight,
  LoaderCircle,
} from 'lucide-react';

import { authApi } from '../shared/authApi.js';

import vitanexLogo from '../assets/vitanex-logo.png';

import monitoringIcon from '../assets/icon-monitoring.png';
import alertsIcon from '../assets/icon-alerts.png';
import securityIcon from '../assets/icon-security.png';

import './auth.css';
import RegisterPatientModal from './RegisterPatientModal.jsx';
import ForgotPasswordModal from './ForgotPasswordModal.jsx';
const features = [
  {
    icon: monitoringIcon,
    text: 'Continuous monitoring at home',
  },
  {
    icon: alertsIcon,
    text: 'Timely alerts and follow-ups',
  },
  {
    icon: securityIcon,
    text: 'Secure and role-based access',
  },
];

export default function LoginPage({ onLogin }) {
  const [role, setRole] = useState('CLINICIAN');
  const [email, setEmail] = useState('');
  const [password, setPassword] = useState('');

  const [showPassword, setShowPassword] = useState(false);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState('');
  const [notice, setNotice] = useState('');
  const [showRegistration, setShowRegistration] = useState(false);
  const [showForgotPassword, setShowForgotPassword] = useState(false);

  function selectRole(selectedRole) {
    setRole(selectedRole);
    setError('');
    setNotice('');
  }

  async function handleLogin(event) {
    event.preventDefault();

    if (loading) return;

    setError('');
    setNotice('');

    if (!email.trim() || !password) {
      setError('Please enter your email and password.');
      return;
    }

    setLoading(true);

    try {
      const result = await authApi.login({
        email: email.trim().toLowerCase(),
        password,
      });

      if (result.role !== role) {
        throw new Error(
          'The selected role does not match your account.'
        );
      }

      if (!result.access_token) {
        throw new Error(
          'Invalid authentication response.'
        );
      }

      setPassword('');
      onLogin(result);

    } catch (err) {
      setError(
        err.message || 'Unable to sign in. Please try again.'
      );

    } finally {
      setLoading(false);
    }
  }

  function openRegistration() {
  setError('');
  setNotice('');
  setShowRegistration(true);
}

  function handleRegistrationSuccess(registeredEmail) {
    setShowRegistration(false);
    setRole('PATIENT');
    setEmail(registeredEmail);
    setPassword('');
    setShowPassword(false);
    setError('');
    setNotice(
      'Account created successfully. Please sign in.'
    );
  }

  function openForgotPassword() {
    setError('');
    setNotice('');
    setShowForgotPassword(true);
  }

  function handlePasswordResetSuccess(registeredEmail, accountRole) {
    setShowForgotPassword(false);
    setRole(accountRole);
    setEmail(registeredEmail);
    setPassword('');
    setShowPassword(false);
    setError('');

    setNotice(
      'Password reset successfully. Please sign in with your new password.'
    );
  }

  return (
    <main className="auth-page">

      {/* LEFT SIDE — BRANDING */}

      <section
        className="auth-hero"
        aria-label="About VitaNex"
      >

        {/* VitaNex branding */}

        <div className="auth-brand">

          <img
            className="auth-brand-logo"
            src={vitanexLogo}
            alt="VitaNex — Remote Care, Connected"
          />

        </div>

        {/* Main headline */}

        <div className="auth-hero-copy">

          <h2 className="auth-hero-title">
            Better
            <br />

            Connected
            <br />

            Care <span>for</span>
            <br />

            <span>
              Healthier
              <br />
              Tomorrows
            </span>
          </h2>

          <p className="auth-hero-description">
            Monitor. Detect. Respond. Together.
          </p>

        </div>

        {/* Feature descriptions */}

        <div className="auth-features">

          {features.map((feature) => (
            <div
              className="auth-feature"
              key={feature.text}
            >

              <img
                className="auth-feature-icon"
                src={feature.icon}
                alt=""
                aria-hidden="true"
              />

              <span>{feature.text}</span>

            </div>
          ))}

        </div>

      </section>


      {/* RIGHT SIDE — LOGIN FORM */}

      <section className="auth-content">

        <div className="auth-card">

          {/* Login heading */}

          <header className="auth-header">

            <h1>
              Welcome to <span>VitaNex</span>
            </h1>

            <p>
              Sign in to continue to your workspace.
            </p>

          </header>

          <p className="auth-notice" style={{ marginTop: 12 }}>
            Academic demonstration developed at Rutgers University
            using synthetic patient data. Not intended for clinical use.
          </p>


          {/* Clinician / Patient selector */}

          <div
            className="auth-role-selector"
            role="group"
            aria-label="Select account role"
          >

            <button
              type="button"
              className={
                role === 'CLINICIAN' ? 'active' : ''
              }
              aria-pressed={role === 'CLINICIAN'}
              onClick={() => selectRole('CLINICIAN')}
              disabled={loading}
            >

              <ShieldPlus size={27} strokeWidth={1.8} />

              <span>Clinician</span>

            </button>

            <button
              type="button"
              className={
                role === 'PATIENT' ? 'active' : ''
              }
              aria-pressed={role === 'PATIENT'}
              onClick={() => selectRole('PATIENT')}
              disabled={loading}
            >

              <UserRound size={27} strokeWidth={1.8} />

              <span>Patient</span>

            </button>

          </div>


          {/* Actual login form */}

          <form
            className="auth-form"
            onSubmit={handleLogin}
            aria-busy={loading}
          >

            {/* Email */}

            <div className="auth-field">

              <label htmlFor="login-email">
                Email address
              </label>

              <div className="auth-input-wrapper">

                <Mail size={23} strokeWidth={1.7} />

                <input
                  id="login-email"
                  name="email"
                  type="email"
                  placeholder="Enter your email address"
                  value={email}
                  onChange={(event) => {
                    setEmail(event.target.value);
                    setError('');
                  }}
                  autoComplete="username"
                  required
                  disabled={loading}
                />

              </div>

            </div>


            {/* Password */}

            <div className="auth-field">

              <label htmlFor="login-password">
                Password
              </label>

              <div className="auth-input-wrapper">

                <LockKeyhole
                  size={23}
                  strokeWidth={1.7}
                />

                <input
                  id="login-password"
                  name="password"
                  type={showPassword ? 'text' : 'password'}
                  placeholder="Enter your password"
                  value={password}
                  onChange={(event) => {
                    setPassword(event.target.value);
                    setError('');
                  }}
                  autoComplete="current-password"
                  required
                  disabled={loading}
                />

                <button
                  type="button"
                  className="auth-password-toggle"
                  onClick={() =>
                    setShowPassword((previous) => !previous)
                  }
                  aria-label={
                    showPassword
                      ? 'Hide password'
                      : 'Show password'
                  }
                  disabled={loading}
                >

                  {showPassword ? (
                    <EyeOff size={23} />
                  ) : (
                    <Eye size={23} />
                  )}

                </button>

              </div>

            </div>


            {/* Error messages */}

            {error && (
              <div
                className="auth-error"
                role="alert"
              >
                {error}
              </div>
            )}

            {notice && (
              <div
                className="auth-notice"
                role="status"
              >
                {notice}
              </div>
            )}


            {/* Sign In */}

            <button
              className="auth-submit"
              type="submit"
              disabled={loading}
            >

              {loading ? (
                <>
                  <LoaderCircle
                    size={24}
                    className="auth-spinner"
                  />
                  Signing In...
                </>
              ) : (
                <>
                  <span>Sign In</span>
                  <ArrowRight
                    size={27}
                    strokeWidth={2}
                  />
                </>
              )}

            </button>

          </form>


          {/* Forgot password */}

          <div className="auth-forgot">

            <button
              type="button"
              className="auth-link"
              onClick={openForgotPassword}
              disabled={loading}
            >
              Forgot Password?
            </button>

          </div>


          <div className="auth-divider" />


          {/* Patient registration */}

          <div className="auth-register">

            <span>New Patient?</span>

            <button
              type="button"
              className="auth-link"
              onClick={openRegistration}
              disabled={loading}
            >
              Register Here
            </button>

          </div>

        </div>

                  </section>

      {showRegistration && (
        <RegisterPatientModal
          onClose={() => setShowRegistration(false)}
          onSuccess={handleRegistrationSuccess}
        />
      )}

      {showForgotPassword && (
        <ForgotPasswordModal
          initialRole={role}
          initialEmail={email}
          onClose={() => setShowForgotPassword(false)}
          onSuccess={handlePasswordResetSuccess}
        />
      )}

    </main>
  );
}
