
import { useEffect, useRef, useState } from 'react';
import {
  UserRoundPlus,
  X,
  Eye,
  EyeOff,
  Info,
  LoaderCircle,
} from 'lucide-react';

import { authApi } from '../shared/authApi.js';
import './auth.css';
const initialForm = {
  first_name: '',
  last_name: '',
  date_of_birth: '',
  email: '',
  phone: '',
  password: '',
  confirm_password: '',
};

function getToday() {
  const now = new Date();
  const year = now.getFullYear();
  const month = String(now.getMonth() + 1).padStart(2, '0');
  const day = String(now.getDate()).padStart(2, '0');

  return `${year}-${month}-${day}`;
}

export default function RegisterPatientModal({
  onClose,
  onSuccess,
}) {
  const dialogRef = useRef(null);
  const submitting = useRef(false);

  const [form, setForm] = useState(initialForm);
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

  function handleChange(event) {
    const { name, value } = event.target;

    setForm((previous) => ({
      ...previous,
      [name]: value,
    }));

    setError('');
  }

  function validateForm() {
    if (!form.first_name.trim() || !form.last_name.trim()) {
      return 'Please enter your first and last name.';
    }

    if (
      form.first_name.trim().length > 80 ||
      form.last_name.trim().length > 80
    ) {
      return 'Names cannot exceed 80 characters.';
    }

    if (!form.date_of_birth) {
      return 'Please enter your date of birth.';
    }

    if (form.date_of_birth > getToday()) {
      return 'Date of birth cannot be in the future.';
    }

    if (!form.email.trim()) {
      return 'Please enter your email address.';
    }

    if (
      form.password.length < 8 ||
      form.password.length > 128
    ) {
      return 'Password must contain 8–128 characters.';
    }

    if (form.password !== form.confirm_password) {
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
      first_name: form.first_name.trim(),
      last_name: form.last_name.trim(),
      date_of_birth: form.date_of_birth,
      email: form.email.trim().toLowerCase(),
      phone: form.phone.trim() || null,
      password: form.password,
      confirm_password: form.confirm_password,
    };

    submitting.current = true;
    setLoading(true);

    try {
      const result = await authApi.registerPatient(payload);

      onSuccess(payload.email, result);

    } catch (err) {
      setError(
        err.message ||
        'Unable to create your account. Please try again.'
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
      aria-labelledby="registration-title"
      onCancel={(event) => {
        event.preventDefault();
        handleClose();
      }}
    >
      <div className="auth-modal-header">

        <div className="auth-modal-heading-icon">
          <UserRoundPlus size={28} />
        </div>

        <div className="auth-modal-heading">
          <h2 id="registration-title">
            Patient Registration
          </h2>

          <p>Create your VitaNex account</p>
        </div>

        <button
          type="button"
          className="auth-modal-close"
          onClick={handleClose}
          disabled={loading}
          aria-label="Close registration"
        >
          <X size={24} />
        </button>

      </div>

      <form
        className="auth-modal-form"
        onSubmit={handleSubmit}
        aria-busy={loading}
      >
        <div className="auth-modal-info">
          <Info size={21} />
          <span>
            Please use fictional personal and medical information only.
            Do not enter real patient or sensitive health information.
            Use a unique demonstration password.
          </span>
        </div>

        <fieldset
          className="auth-modal-grid"
          disabled={loading}
        >

          <div className="auth-modal-field">
            <label htmlFor="reg-first-name">
              First Name <span>*</span>
            </label>

            <input
              id="reg-first-name"
              name="first_name"
              placeholder="John"
              value={form.first_name}
              onChange={handleChange}
              autoComplete="off"
              maxLength={80}
              required
            />
          </div>

          <div className="auth-modal-field">
            <label htmlFor="reg-last-name">
              Last Name <span>*</span>
            </label>

            <input
              id="reg-last-name"
              name="last_name"
              placeholder="Doe"
              value={form.last_name}
              onChange={handleChange}
              autoComplete="off"
              maxLength={80}
              required
            />
          </div>

          <div className="auth-modal-field">
            <label htmlFor="reg-dob">
              Date of Birth <span>*</span>
            </label>

            <input
              id="reg-dob"
              type="date"
              name="date_of_birth"
              value={form.date_of_birth}
              onChange={handleChange}
              max={getToday()}
              autoComplete="off"
              required
            />
          </div>

          <div className="auth-modal-field">
            <label htmlFor="reg-phone">
              Phone <small>(Optional)</small>
            </label>

            <input
              id="reg-phone"
              type="tel"
              name="phone"
              placeholder="202-555-0142"
              value={form.phone}
              onChange={handleChange}
              autoComplete="off"
            />
          </div>

          <div className="auth-modal-field full-width">
            <label htmlFor="reg-email">
              Email Address <span>*</span>
            </label>

            <input
              id="reg-email"
              type="email"
              name="email"
              placeholder="john.doe@vitanex.example"
              value={form.email}
              onChange={handleChange}
              autoComplete="off"
              required
            />
          </div>

          <div className="auth-modal-field">
            <label htmlFor="reg-password">
              Password <span>*</span>
            </label>

            <div className="auth-modal-password">
              <input
                id="reg-password"
                type={showPassword ? 'text' : 'password'}
                name="password"
                placeholder="Create demo password"
                value={form.password}
                onChange={handleChange}
                autoComplete="new-password"
                minLength={8}
                maxLength={128}
                required
              />

              <button
                type="button"
                onClick={() => setShowPassword(!showPassword)}
                aria-label={
                  showPassword ? 'Hide password' : 'Show password'
                }
              >
                {showPassword
                  ? <EyeOff size={20} />
                  : <Eye size={20} />}
              </button>
            </div>
          </div>

          <div className="auth-modal-field">
            <label htmlFor="reg-confirm-password">
              Confirm Password <span>*</span>
            </label>

            <div className="auth-modal-password">
              <input
                id="reg-confirm-password"
                type={showConfirm ? 'text' : 'password'}
                name="confirm_password"
                placeholder="Confirm password"
                value={form.confirm_password}
                onChange={handleChange}
                autoComplete="new-password"
                required
              />

              <button
                type="button"
                onClick={() => setShowConfirm(!showConfirm)}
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

        <div className="auth-modal-info">
          <Info size={21} />

          <span>
            A clinician will be automatically assigned to
            you upon successful registration.
          </span>
        </div>

        {error && (
          <div className="auth-modal-error" role="alert">
            {error}
          </div>
        )}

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
              Creating Account...
            </>
          ) : (
            'Create Account'
          )}
        </button>

        <div className="auth-modal-footer">
          Already have an account?

          <button
            type="button"
            onClick={handleClose}
            disabled={loading}
          >
            Sign In
          </button>
        </div>

      </form>
    </dialog>
  );
}
