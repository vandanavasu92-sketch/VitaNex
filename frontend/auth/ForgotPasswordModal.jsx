
import { useEffect, useRef, useState } from 'react';

import {
  LockKeyhole,
  ShieldPlus,
  UserRound,
  X,
  Eye,
  EyeOff,
  LoaderCircle,
} from 'lucide-react';

import { authApi } from '../shared/authApi.js';
import './auth.css';

const initialForm = {
  account_id: '',
  first_name: '',
  last_name: '',
  email: '',
  date_of_birth: '',
  new_password: '',
  confirm_password: '',
};

function getToday() {
  const now = new Date();

  const year = now.getFullYear();
  const month = String(now.getMonth() + 1).padStart(2, '0');
  const day = String(now.getDate()).padStart(2, '0');

  return `${year}-${month}-${day}`;
}

export default function ForgotPasswordModal({
  initialRole = 'PATIENT',
  initialEmail = '',
  onClose,
  onSuccess,
}) {
  const dialogRef = useRef(null);
  const submitting = useRef(false);

  const [role, setRole] = useState(initialRole);

  const [form, setForm] = useState({
    ...initialForm,
    email: initialEmail,
  });

  const [error, setError] = useState('');
  const [loading, setLoading] = useState(false);

  const [showPassword, setShowPassword] = useState(false);
  const [showConfirm, setShowConfirm] = useState(false);

  useEffect(() => {
    const dialog = dialogRef.current;

    if (dialog && !dialog.open) {
      dialog.showModal();
    }

    return () => {
      if (dialog?.open) {
        dialog.close();
      }
    };
  }, []);

  function handleRoleChange(selectedRole) {
    if (selectedRole === role) return;

    setRole(selectedRole);
    setForm({ ...initialForm });

    setShowPassword(false);
    setShowConfirm(false);
    setError('');
  }

  function handleChange(event) {
    const { name, value } = event.target;

    setForm((previous) => ({
      ...previous,
      [name]: value,
    }));

    setError('');
  }

  function validateForm() {
    const accountId = Number(form.account_id);

    if (
      !Number.isSafeInteger(accountId) ||
      accountId <= 0
    ) {
      return 'Please enter a valid account ID.';
    }

    if (
      !form.first_name.trim() ||
      !form.last_name.trim()
    ) {
      return 'Please enter your first and last name.';
    }

    if (!form.email.trim()) {
      return 'Please enter your registered email address.';
    }

    if (role === 'PATIENT') {
      if (!form.date_of_birth) {
        return 'Please enter your date of birth.';
      }

      if (form.date_of_birth > getToday()) {
        return 'Date of birth cannot be in the future.';
      }
    }

    if (
      form.new_password.length < 8 ||
      form.new_password.length > 128
    ) {
      return 'Password must contain 8–128 characters.';
    }

    if (form.new_password !== form.confirm_password) {
      return 'Passwords do not match.';
    }

    return '';
  }

  async function handleSubmit(event) {
    event.preventDefault();

    if (submitting.current) return;

    setError('');

    const validationError = validateForm();

    if (validationError) {
      setError(validationError);
      return;
    }

    const payload = {
      account_type: role,
      account_id: Number(form.account_id),
      first_name: form.first_name.trim(),
      last_name: form.last_name.trim(),
      email: form.email.trim().toLowerCase(),

      date_of_birth:
        role === 'PATIENT'
          ? form.date_of_birth
          : null,

      new_password: form.new_password,
      confirm_password: form.confirm_password,
    };

    submitting.current = true;
    setLoading(true);

    try {
      await authApi.resetPassword(payload);

      onSuccess(payload.email, role);

    } catch (err) {
      setError(
        err.message ||
        'Unable to reset your password. Please try again.'
      );

    } finally {
      submitting.current = false;
      setLoading(false);
    }
  }

  function handleClose() {
    if (!submitting.current) {
      onClose();
    }
  }

  return (
    <dialog
      ref={dialogRef}
      className="auth-modal"
      aria-labelledby="recovery-title"
      onCancel={(event) => {
        event.preventDefault();
        handleClose();
      }}
    >

      {/* Header */}

      <div className="auth-modal-header">

        <div className="auth-modal-heading-icon">
          <LockKeyhole size={28} />
        </div>

        <div className="auth-modal-heading">

          <h2 id="recovery-title">
            Reset Password
          </h2>

          <p>
            Verify your account to reset your password
          </p>

        </div>

        <button
          type="button"
          className="auth-modal-close"
          onClick={handleClose}
          disabled={loading}
          aria-label="Close password recovery"
        >
          <X size={24} />
        </button>

      </div>

      <form
        className="auth-modal-form"
        onSubmit={handleSubmit}
        aria-busy={loading}
      >

        {/* Account role */}

        <div
          className="auth-modal-role-selector"
          role="group"
          aria-label="Select account type"
        >

          <button
            type="button"
            className={
              role === 'CLINICIAN' ? 'active' : ''
            }
            onClick={() => handleRoleChange('CLINICIAN')}
            aria-pressed={role === 'CLINICIAN'}
            disabled={loading}
          >
            <ShieldPlus size={22} />
            Clinician
          </button>

          <button
            type="button"
            className={
              role === 'PATIENT' ? 'active' : ''
            }
            onClick={() => handleRoleChange('PATIENT')}
            aria-pressed={role === 'PATIENT'}
            disabled={loading}
          >
            <UserRound size={22} />
            Patient
          </button>

        </div>

        <fieldset
          className="auth-modal-grid"
          disabled={loading}
        >

          {/* Account ID */}

          <div
            className={
              role === 'PATIENT'
                ? 'auth-modal-field'
                : 'auth-modal-field full-width'
            }
          >

            <label htmlFor="reset-account-id">
              {role === 'PATIENT'
                ? 'Patient ID'
                : 'Clinician ID'} <span>*</span>
            </label>

            <input
              id="reset-account-id"
              type="number"
              name="account_id"
              min={1}
              step={1}
              placeholder="Enter account ID"
              value={form.account_id}
              onChange={handleChange}
              required
            />

          </div>

          {/* Patient date of birth */}

          {role === 'PATIENT' && (

            <div className="auth-modal-field">

              <label htmlFor="reset-dob">
                Date of Birth <span>*</span>
              </label>

              <input
                id="reset-dob"
                type="date"
                name="date_of_birth"
                value={form.date_of_birth}
                max={getToday()}
                onChange={handleChange}
                autoComplete="bday"
                required
              />

            </div>

          )}

          {/* First name */}

          <div className="auth-modal-field">

            <label htmlFor="reset-first-name">
              First Name <span>*</span>
            </label>

            <input
              id="reset-first-name"
              name="first_name"
              placeholder="Enter first name"
              value={form.first_name}
              onChange={handleChange}
              autoComplete="given-name"
              required
            />

          </div>

          {/* Last name */}

          <div className="auth-modal-field">

            <label htmlFor="reset-last-name">
              Last Name <span>*</span>
            </label>

            <input
              id="reset-last-name"
              name="last_name"
              placeholder="Enter last name"
              value={form.last_name}
              onChange={handleChange}
              autoComplete="family-name"
              required
            />

          </div>

          {/* Email */}

          <div className="auth-modal-field full-width">

            <label htmlFor="reset-email">
              Email Address <span>*</span>
            </label>

            <input
              id="reset-email"
              type="email"
              name="email"
              placeholder="Enter registered email address"
              value={form.email}
              onChange={handleChange}
              autoComplete="email"
              required
            />

          </div>

          {/* New password */}

          <div className="auth-modal-field">

            <label htmlFor="reset-password">
              New Password <span>*</span>
            </label>

            <div className="auth-modal-password">

              <input
                id="reset-password"
                type={showPassword ? 'text' : 'password'}
                name="new_password"
                placeholder="Enter new password"
                value={form.new_password}
                onChange={handleChange}
                autoComplete="new-password"
                minLength={8}
                maxLength={128}
                required
              />

              <button
                type="button"
                onClick={() =>
                  setShowPassword((previous) => !previous)
                }
                aria-label={
                  showPassword
                    ? 'Hide new password'
                    : 'Show new password'
                }
              >
                {showPassword
                  ? <EyeOff size={20} />
                  : <Eye size={20} />}
              </button>

            </div>

          </div>

          {/* Confirm password */}

          <div className="auth-modal-field">

            <label htmlFor="reset-confirm-password">
              Confirm Password <span>*</span>
            </label>

            <div className="auth-modal-password">

              <input
                id="reset-confirm-password"
                type={showConfirm ? 'text' : 'password'}
                name="confirm_password"
                placeholder="Confirm new password"
                value={form.confirm_password}
                onChange={handleChange}
                autoComplete="new-password"
                maxLength={128}
                required
              />

              <button
                type="button"
                onClick={() =>
                  setShowConfirm((previous) => !previous)
                }
                aria-label={
                  showConfirm
                    ? 'Hide confirm password'
                    : 'Show confirm password'
                }
              >
                {showConfirm
                  ? <EyeOff size={20} />
                  : <Eye size={20} />}
              </button>

            </div>

          </div>

        </fieldset>

        <p className="auth-modal-hint">
          Password must contain 8–128 characters.
        </p>

        {/* Error message */}

        {error && (
          <div className="auth-modal-error" role="alert">
            {error}
          </div>
        )}

        {/* Submit */}

        <button
          type="submit"
          className="auth-modal-submit"
          disabled={loading}
        >
          {loading ? (
            <>
              <LoaderCircle
                size={21}
                className="auth-spinner"
              />
              Resetting Password...
            </>
          ) : (
            'Reset Password'
          )}
        </button>

        <div className="auth-modal-footer">

          <button
            type="button"
            onClick={handleClose}
            disabled={loading}
          >
            Back to Sign In
          </button>

        </div>

      </form>

    </dialog>
  );
}
