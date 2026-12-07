CREATE TABLE monitoring_schedule (
    schedule_id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    plan_id BIGINT NOT NULL REFERENCES monitoring_plan(plan_id),
    vital_type_id SMALLINT NOT NULL REFERENCES vital_type(vital_type_id),

    frequency_type VARCHAR(15) NOT NULL
        CHECK (frequency_type IN ('DAILY', 'SPECIFIC_DAYS', 'INTERVAL')),

    scheduled_time TIME,
    days_of_week SMALLINT[],
    interval_minutes INTEGER,

    grace_period_minutes INTEGER NOT NULL DEFAULT 30
        CHECK (grace_period_minutes >= 0),

    escalation_delay_minutes INTEGER
        CHECK (escalation_delay_minutes > 0),

    expected_source VARCHAR(10) NOT NULL
        CHECK (expected_source IN ('DEVICE', 'MANUAL')),

    device_id BIGINT REFERENCES device(device_id),

    schedule_status VARCHAR(10) NOT NULL DEFAULT 'ACTIVE'
        CHECK (schedule_status IN ('ACTIVE', 'PAUSED', 'ENDED')),

    effective_from TIMESTAMPTZ NOT NULL DEFAULT clock_timestamp(),

    UNIQUE (plan_id, vital_type_id, scheduled_time),

    CONSTRAINT chk_schedule_frequency CHECK (
        (
            frequency_type = 'DAILY'
            AND scheduled_time IS NOT NULL
            AND days_of_week IS NULL
            AND interval_minutes IS NULL
        )
        OR
        (
            frequency_type = 'SPECIFIC_DAYS'
            AND scheduled_time IS NOT NULL
            AND days_of_week IS NOT NULL
            AND interval_minutes IS NULL
        )
        OR
        (
            frequency_type = 'INTERVAL'
            AND scheduled_time IS NULL
            AND days_of_week IS NULL
            AND interval_minutes IS NOT NULL
            AND interval_minutes > 0
        )
    ),

    CONSTRAINT chk_schedule_weekdays CHECK (
        days_of_week IS NULL
        OR (
            cardinality(days_of_week) > 0
            AND days_of_week <@ ARRAY[1,2,3,4,5,6,7]::SMALLINT[]
        )
    ),

    CHECK (
        (expected_source = 'DEVICE' AND device_id IS NOT NULL)
        OR
        (expected_source = 'MANUAL' AND device_id IS NULL)
    )
);

CREATE UNIQUE INDEX ux_monitoring_schedule_interval
ON monitoring_schedule (plan_id, vital_type_id, interval_minutes)
WHERE frequency_type = 'INTERVAL';
