
import { useEffect, useMemo, useState } from 'react';
import { useNavigate } from 'react-router-dom';
import {
  Users,
  Search,
  RefreshCw,
  UserRound,
  Mail,
  FileText,
  ClipboardList,
  ChevronLeft,
  ChevronRight,
  AlertCircle,
} from 'lucide-react';

import { clinicalApi } from '../shared/clinicalApi.js';
import './assignedPatients.css';

const PAGE_SIZE = 10;

function patientName(patient) {
  return [patient.first_name, patient.last_name]
    .filter(Boolean)
    .join(' ') || 'Unnamed patient';
}

function patientInitials(patient) {
  return [
    patient.first_name?.[0],
    patient.last_name?.[0],
  ]
    .filter(Boolean)
    .join('')
    .toUpperCase() || 'P';
}

export default function AssignedPatients({ token }) {
  const navigate = useNavigate();

  const [patients, setPatients] = useState([]);
  const [search, setSearch] = useState('');
  const [page, setPage] = useState(1);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState('');
  const [refreshKey, setRefreshKey] = useState(0);

  useEffect(() => {
    let active = true;

    async function loadPatients() {
      setLoading(true);
      setError('');

      try {
        const data = await clinicalApi.assignedPatients(token);

        if (!Array.isArray(data)) {
          throw new Error('Unexpected patient directory response.');
        }

        if (active) {
          setPatients(data);
          setPage(1);
        }
      } catch (err) {
        if (active) {
          setPatients([]);
          setError(
            err.message || 'Unable to load assigned patients.'
          );
        }
      } finally {
        if (active) {
          setLoading(false);
        }
      }
    }

    loadPatients();

    return () => {
      active = false;
    };
  }, [token, refreshKey]);

  const filteredPatients = useMemo(() => {
    const query = search.trim().toLowerCase();

    if (!query) return patients;

    return patients.filter((patient) =>
      [
        patientName(patient),
        String(patient.patient_id),
        patient.email || '',
      ].some((value) =>
        value.toLowerCase().includes(query)
      )
    );
  }, [patients, search]);

  const totalPages = Math.max(
    1,
    Math.ceil(filteredPatients.length / PAGE_SIZE)
  );

  const currentPage = Math.min(page, totalPages);
  const startIndex = (currentPage - 1) * PAGE_SIZE;

  const visiblePatients = filteredPatients.slice(
    startIndex,
    startIndex + PAGE_SIZE
  );

  function refresh() {
    setRefreshKey((previous) => previous + 1);
  }

  return (
    <section className="ap-page">
      <div className="ap-heading">
        <div>
          <h1>Assigned Patients</h1>
          <p>
            View patient records and manage clinical monitoring
            for your assigned patients.
          </p>
        </div>

        <button
          type="button"
          className="ap-secondary-button"
          onClick={refresh}
          disabled={loading}
        >
          <RefreshCw size={17} />
          Refresh
        </button>
      </div>

      {loading ? (
        <div className="ap-state" role="status">
          Loading assigned patients...
        </div>
      ) : error ? (
        <div className="ap-state ap-error" role="alert">
          <AlertCircle size={24} />
          <h2>Unable to load patients</h2>
          <p>{error}</p>

          <button
            type="button"
            className="ap-secondary-button"
            onClick={refresh}
          >
            Try again
          </button>
        </div>
      ) : (
        <>
          <div className="ap-summary">
            <div className="ap-summary-icon">
              <Users size={26} />
            </div>

            <div>
              <p>Total assigned patients</p>
              <strong>{patients.length}</strong>
            </div>
          </div>

          <div className="ap-directory">
            <div className="ap-directory-heading">
              <div>
                <h2>Patient directory</h2>
                <p>
                  {filteredPatients.length} patient
                  {filteredPatients.length !== 1 ? 's' : ''} found
                </p>
              </div>

              <div className="ap-search">
                <Search size={19} />

                <input
                  type="search"
                  aria-label="Search assigned patients"
                  placeholder="Search name, ID or email"
                  value={search}
                  onChange={(event) => {
                    setSearch(event.target.value);
                    setPage(1);
                  }}
                />
              </div>
            </div>

            {visiblePatients.length === 0 ? (
              <div className="ap-state">
                <UserRound size={32} />

                <h3>
                  {patients.length === 0
                    ? 'No assigned patients'
                    : 'No matching patients'}
                </h3>

                <p>
                  {patients.length === 0
                    ? 'No patients are currently assigned to your account.'
                    : 'Try a different name, patient ID or email.'}
                </p>

                {search && (
                  <button
                    type="button"
                    className="ap-secondary-button"
                    onClick={() => {
                      setSearch('');
                      setPage(1);
                    }}
                  >
                    Clear search
                  </button>
                )}
              </div>
            ) : (
              <>
                <div className="ap-patient-list">
                  {visiblePatients.map((patient) => (
                    <article
                      className="ap-patient-row"
                      key={patient.patient_id}
                    >
                      <div className="ap-patient-identity">
                        <div
                          className="ap-avatar"
                          aria-hidden="true"
                        >
                          {patientInitials(patient)}
                        </div>

                        <div className="ap-patient-details">
                          <h3>{patientName(patient)}</h3>

                          <p>
                            Patient ID: {patient.patient_id}
                          </p>

                          <p className="ap-email">
                            <Mail size={14} />
                            {patient.email || 'Email unavailable'}
                          </p>
                        </div>
                      </div>

                      <div className="ap-patient-actions">
                        <button
                          type="button"
                          className="ap-primary-button"
                          onClick={() =>
                            navigate(
                              `/clinician/patients/${patient.patient_id}`
                            )
                          }
                        >
                          <FileText size={16} />
                          View record
                        </button>

                        <button
                          type="button"
                          className="ap-secondary-button"
                          onClick={() =>
                            navigate(
                              `/clinician/monitoring-plans?patient_id=${patient.patient_id}`
                            )
                          }
                        >
                          <ClipboardList size={16} />
                          Monitoring plan
                        </button>
                      </div>
                    </article>
                  ))}
                </div>

                <div className="ap-pagination">
                  <p>
                    Showing {startIndex + 1}–
                    {startIndex + visiblePatients.length} of{' '}
                    {filteredPatients.length} patients
                  </p>

                  <div className="ap-pagination-controls">
                    <button
                      type="button"
                      aria-label="Previous page"
                      disabled={currentPage === 1}
                      onClick={() =>
                        setPage(currentPage - 1)
                      }
                    >
                      <ChevronLeft size={19} />
                    </button>

                    <span>
                      {currentPage} / {totalPages}
                    </span>

                    <button
                      type="button"
                      aria-label="Next page"
                      disabled={currentPage === totalPages}
                      onClick={() =>
                        setPage(currentPage + 1)
                      }
                    >
                      <ChevronRight size={19} />
                    </button>
                  </div>
                </div>
              </>
            )}
          </div>
        </>
      )}
    </section>
  );
}
