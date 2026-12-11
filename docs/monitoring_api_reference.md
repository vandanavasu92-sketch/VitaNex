# Monitoring and Clinical Data API Reference

## 1. Overview

API contracts generated from the implemented FastAPI application.

Base URL for local development: http://localhost:8000

Authenticated requests require an Authorization header
with a Bearer access token.

Patients access their own records. Clinicians access assigned
patients only. Occurrence evaluation is controlled by the
system service, not by patient or clinician clients.

## 2. Endpoint Summary

| Method | Endpoint |
|---|---|
| GET | `/clinicians/patients/{patient_id}/devices` |
| GET | `/clinicians/patients/{patient_id}/devices/{device_id}/status-history` |
| GET | `/clinicians/patients/{patient_id}/monitoring-adherence` |
| GET | `/clinicians/patients/{patient_id}/monitoring-occurrences` |
| GET | `/clinicians/patients/{patient_id}/monitoring-plan` |
| POST | `/clinicians/patients/{patient_id}/monitoring-plan` |
| PATCH | `/clinicians/patients/{patient_id}/monitoring-plan/{plan_id}` |
| GET | `/clinicians/patients/{patient_id}/monitoring-plans` |
| POST | `/clinicians/patients/{patient_id}/monitoring-plans/{plan_id}/schedules` |
| GET | `/clinicians/patients/{patient_id}/monitoring-plans/{plan_id}/schedules` |
| PATCH | `/clinicians/patients/{patient_id}/monitoring-plans/{plan_id}/schedules/{schedule_id}` |
| GET | `/clinicians/patients/{patient_id}/monitoring-schedules` |
| GET | `/clinicians/patients/{patient_id}/vitals` |
| GET | `/clinicians/patients/{patient_id}/vitals/{reading_id}` |
| GET | `/patients/me/devices` |
| GET | `/patients/me/devices/{device_id}/status-history` |
| GET | `/patients/me/monitoring-adherence` |
| GET | `/patients/me/monitoring-occurrences` |
| GET | `/patients/me/monitoring-plan` |
| GET | `/patients/me/monitoring-schedules` |
| POST | `/patients/me/vitals` |
| GET | `/patients/me/vitals` |
| GET | `/patients/me/vitals/{reading_id}` |

## 3. Endpoint Contracts

### GET /clinicians/patients/{patient_id}/devices

Get Patient Devices

| Parameter | Location | Required | Schema |
|---|---|---|---|
| patient_id | path | True | `{"type": "integer", "title": "Patient Id"}` |

**OpenAPI response definitions:**

~~~json
{
  "200": {
    "description": "Successful Response",
    "content": {
      "application/json": {
        "schema": {}
      }
    }
  },
  "422": {
    "description": "Validation Error",
    "content": {
      "application/json": {
        "schema": {
          "properties": {
            "detail": {
              "items": {
                "properties": {
                  "loc": {
                    "items": {
                      "anyOf": [
                        {
                          "type": "string"
                        },
                        {
                          "type": "integer"
                        }
                      ]
                    },
                    "type": "array",
                    "title": "Location"
                  },
                  "msg": {
                    "type": "string",
                    "title": "Message"
                  },
                  "type": {
                    "type": "string",
                    "title": "Error Type"
                  },
                  "input": {
                    "title": "Input"
                  },
                  "ctx": {
                    "type": "object",
                    "title": "Context"
                  }
                },
                "type": "object",
                "required": [
                  "loc",
                  "msg",
                  "type"
                ],
                "title": "ValidationError"
              },
              "type": "array",
              "title": "Detail"
            }
          },
          "type": "object",
          "title": "HTTPValidationError"
        }
      }
    }
  }
}
~~~

### GET /clinicians/patients/{patient_id}/devices/{device_id}/status-history

Get Patient Device Status History

| Parameter | Location | Required | Schema |
|---|---|---|---|
| patient_id | path | True | `{"type": "integer", "title": "Patient Id"}` |
| device_id | path | True | `{"type": "integer", "title": "Device Id"}` |
| limit | query | False | `{"type": "integer", "maximum": 100, "minimum": 1, "default": 50, "title": "Limit"}` |
| offset | query | False | `{"type": "integer", "minimum": 0, "default": 0, "title": "Offset"}` |

**OpenAPI response definitions:**

~~~json
{
  "200": {
    "description": "Successful Response",
    "content": {
      "application/json": {
        "schema": {}
      }
    }
  },
  "422": {
    "description": "Validation Error",
    "content": {
      "application/json": {
        "schema": {
          "properties": {
            "detail": {
              "items": {
                "properties": {
                  "loc": {
                    "items": {
                      "anyOf": [
                        {
                          "type": "string"
                        },
                        {
                          "type": "integer"
                        }
                      ]
                    },
                    "type": "array",
                    "title": "Location"
                  },
                  "msg": {
                    "type": "string",
                    "title": "Message"
                  },
                  "type": {
                    "type": "string",
                    "title": "Error Type"
                  },
                  "input": {
                    "title": "Input"
                  },
                  "ctx": {
                    "type": "object",
                    "title": "Context"
                  }
                },
                "type": "object",
                "required": [
                  "loc",
                  "msg",
                  "type"
                ],
                "title": "ValidationError"
              },
              "type": "array",
              "title": "Detail"
            }
          },
          "type": "object",
          "title": "HTTPValidationError"
        }
      }
    }
  }
}
~~~

### GET /clinicians/patients/{patient_id}/monitoring-adherence

Get Patient Monitoring Adherence

| Parameter | Location | Required | Schema |
|---|---|---|---|
| patient_id | path | True | `{"type": "integer", "title": "Patient Id"}` |
| from_date | query | False | `{"anyOf": [{"type": "string", "format": "date"}, {"type": "null"}], "title": "From Date"}` |
| to_date | query | False | `{"anyOf": [{"type": "string", "format": "date"}, {"type": "null"}], "title": "To Date"}` |
| vital_type_id | query | False | `{"anyOf": [{"type": "integer", "maximum": 9, "minimum": 1}, {"type": "null"}], "title": "Vital Type Id"}` |

**OpenAPI response definitions:**

~~~json
{
  "200": {
    "description": "Successful Response",
    "content": {
      "application/json": {
        "schema": {}
      }
    }
  },
  "422": {
    "description": "Validation Error",
    "content": {
      "application/json": {
        "schema": {
          "properties": {
            "detail": {
              "items": {
                "properties": {
                  "loc": {
                    "items": {
                      "anyOf": [
                        {
                          "type": "string"
                        },
                        {
                          "type": "integer"
                        }
                      ]
                    },
                    "type": "array",
                    "title": "Location"
                  },
                  "msg": {
                    "type": "string",
                    "title": "Message"
                  },
                  "type": {
                    "type": "string",
                    "title": "Error Type"
                  },
                  "input": {
                    "title": "Input"
                  },
                  "ctx": {
                    "type": "object",
                    "title": "Context"
                  }
                },
                "type": "object",
                "required": [
                  "loc",
                  "msg",
                  "type"
                ],
                "title": "ValidationError"
              },
              "type": "array",
              "title": "Detail"
            }
          },
          "type": "object",
          "title": "HTTPValidationError"
        }
      }
    }
  }
}
~~~

### GET /clinicians/patients/{patient_id}/monitoring-occurrences

Get Patient Monitoring Occurrences

| Parameter | Location | Required | Schema |
|---|---|---|---|
| patient_id | path | True | `{"type": "integer", "title": "Patient Id"}` |
| from_date | query | False | `{"anyOf": [{"type": "string", "format": "date"}, {"type": "null"}], "title": "From Date"}` |
| to_date | query | False | `{"anyOf": [{"type": "string", "format": "date"}, {"type": "null"}], "title": "To Date"}` |
| vital_type_id | query | False | `{"anyOf": [{"type": "integer", "maximum": 9, "minimum": 1}, {"type": "null"}], "title": "Vital Type Id"}` |
| status | query | False | `{"anyOf": [{"enum": ["PENDING", "COMPLETED", "MISSED", "CANCELLED"], "type": "string"}, {"type": "null"}], "title": "Status"}` |
| limit | query | False | `{"type": "integer", "maximum": 100, "minimum": 1, "default": 50, "title": "Limit"}` |
| offset | query | False | `{"type": "integer", "maximum": 2147483647, "minimum": 0, "default": 0, "title": "Offset"}` |

**OpenAPI response definitions:**

~~~json
{
  "200": {
    "description": "Successful Response",
    "content": {
      "application/json": {
        "schema": {}
      }
    }
  },
  "422": {
    "description": "Validation Error",
    "content": {
      "application/json": {
        "schema": {
          "properties": {
            "detail": {
              "items": {
                "properties": {
                  "loc": {
                    "items": {
                      "anyOf": [
                        {
                          "type": "string"
                        },
                        {
                          "type": "integer"
                        }
                      ]
                    },
                    "type": "array",
                    "title": "Location"
                  },
                  "msg": {
                    "type": "string",
                    "title": "Message"
                  },
                  "type": {
                    "type": "string",
                    "title": "Error Type"
                  },
                  "input": {
                    "title": "Input"
                  },
                  "ctx": {
                    "type": "object",
                    "title": "Context"
                  }
                },
                "type": "object",
                "required": [
                  "loc",
                  "msg",
                  "type"
                ],
                "title": "ValidationError"
              },
              "type": "array",
              "title": "Detail"
            }
          },
          "type": "object",
          "title": "HTTPValidationError"
        }
      }
    }
  }
}
~~~

### GET /clinicians/patients/{patient_id}/monitoring-plan

Get Patient Monitoring Plan

| Parameter | Location | Required | Schema |
|---|---|---|---|
| patient_id | path | True | `{"type": "integer", "title": "Patient Id"}` |

**OpenAPI response definitions:**

~~~json
{
  "200": {
    "description": "Successful Response",
    "content": {
      "application/json": {
        "schema": {}
      }
    }
  },
  "422": {
    "description": "Validation Error",
    "content": {
      "application/json": {
        "schema": {
          "properties": {
            "detail": {
              "items": {
                "properties": {
                  "loc": {
                    "items": {
                      "anyOf": [
                        {
                          "type": "string"
                        },
                        {
                          "type": "integer"
                        }
                      ]
                    },
                    "type": "array",
                    "title": "Location"
                  },
                  "msg": {
                    "type": "string",
                    "title": "Message"
                  },
                  "type": {
                    "type": "string",
                    "title": "Error Type"
                  },
                  "input": {
                    "title": "Input"
                  },
                  "ctx": {
                    "type": "object",
                    "title": "Context"
                  }
                },
                "type": "object",
                "required": [
                  "loc",
                  "msg",
                  "type"
                ],
                "title": "ValidationError"
              },
              "type": "array",
              "title": "Detail"
            }
          },
          "type": "object",
          "title": "HTTPValidationError"
        }
      }
    }
  }
}
~~~

### POST /clinicians/patients/{patient_id}/monitoring-plan

Create Patient Monitoring Plan

| Parameter | Location | Required | Schema |
|---|---|---|---|
| patient_id | path | True | `{"type": "integer", "title": "Patient Id"}` |

**Request body:**

~~~json
{
  "required": true,
  "content": {
    "application/json": {
      "schema": {
        "properties": {
          "plan_name": {
            "type": "string",
            "maxLength": 120,
            "minLength": 1,
            "title": "Plan Name"
          },
          "start_date": {
            "type": "string",
            "format": "date",
            "title": "Start Date"
          },
          "end_date": {
            "anyOf": [
              {
                "type": "string",
                "format": "date"
              },
              {
                "type": "null"
              }
            ],
            "title": "End Date"
          }
        },
        "additionalProperties": false,
        "type": "object",
        "required": [
          "plan_name",
          "start_date"
        ],
        "title": "MonitoringPlanCreate"
      }
    }
  }
}
~~~

**OpenAPI response definitions:**

~~~json
{
  "201": {
    "description": "Successful Response",
    "content": {
      "application/json": {
        "schema": {}
      }
    }
  },
  "401": {
    "description": "Invalid or expired authentication token"
  },
  "403": {
    "description": "Plan creation is not permitted"
  },
  "404": {
    "description": "Patient not found"
  },
  "409": {
    "description": "Patient already has an active monitoring plan"
  },
  "422": {
    "description": "Validation Error",
    "content": {
      "application/json": {
        "schema": {
          "properties": {
            "detail": {
              "items": {
                "properties": {
                  "loc": {
                    "items": {
                      "anyOf": [
                        {
                          "type": "string"
                        },
                        {
                          "type": "integer"
                        }
                      ]
                    },
                    "type": "array",
                    "title": "Location"
                  },
                  "msg": {
                    "type": "string",
                    "title": "Message"
                  },
                  "type": {
                    "type": "string",
                    "title": "Error Type"
                  },
                  "input": {
                    "title": "Input"
                  },
                  "ctx": {
                    "type": "object",
                    "title": "Context"
                  }
                },
                "type": "object",
                "required": [
                  "loc",
                  "msg",
                  "type"
                ],
                "title": "ValidationError"
              },
              "type": "array",
              "title": "Detail"
            }
          },
          "type": "object",
          "title": "HTTPValidationError"
        }
      }
    }
  }
}
~~~

### PATCH /clinicians/patients/{patient_id}/monitoring-plan/{plan_id}

Update Patient Monitoring Plan

| Parameter | Location | Required | Schema |
|---|---|---|---|
| patient_id | path | True | `{"type": "integer", "title": "Patient Id"}` |
| plan_id | path | True | `{"type": "integer", "title": "Plan Id"}` |

**Request body:**

~~~json
{
  "required": true,
  "content": {
    "application/json": {
      "schema": {
        "properties": {
          "plan_name": {
            "anyOf": [
              {
                "type": "string",
                "maxLength": 120,
                "minLength": 1
              },
              {
                "type": "null"
              }
            ],
            "title": "Plan Name"
          },
          "start_date": {
            "anyOf": [
              {
                "type": "string",
                "format": "date"
              },
              {
                "type": "null"
              }
            ],
            "title": "Start Date"
          },
          "end_date": {
            "anyOf": [
              {
                "type": "string",
                "format": "date"
              },
              {
                "type": "null"
              }
            ],
            "title": "End Date"
          },
          "status": {
            "anyOf": [
              {
                "type": "string",
                "enum": [
                  "ACTIVE",
                  "COMPLETED",
                  "CANCELLED"
                ]
              },
              {
                "type": "null"
              }
            ],
            "title": "Status"
          }
        },
        "additionalProperties": false,
        "type": "object",
        "title": "MonitoringPlanUpdate"
      }
    }
  }
}
~~~

**OpenAPI response definitions:**

~~~json
{
  "200": {
    "description": "Successful Response",
    "content": {
      "application/json": {
        "schema": {}
      }
    }
  },
  "401": {
    "description": "Invalid or expired authentication token"
  },
  "403": {
    "description": "Plan update is not permitted"
  },
  "404": {
    "description": "Patient or monitoring plan not found"
  },
  "409": {
    "description": "Monitoring plan is no longer active"
  },
  "422": {
    "description": "Validation Error",
    "content": {
      "application/json": {
        "schema": {
          "properties": {
            "detail": {
              "items": {
                "properties": {
                  "loc": {
                    "items": {
                      "anyOf": [
                        {
                          "type": "string"
                        },
                        {
                          "type": "integer"
                        }
                      ]
                    },
                    "type": "array",
                    "title": "Location"
                  },
                  "msg": {
                    "type": "string",
                    "title": "Message"
                  },
                  "type": {
                    "type": "string",
                    "title": "Error Type"
                  },
                  "input": {
                    "title": "Input"
                  },
                  "ctx": {
                    "type": "object",
                    "title": "Context"
                  }
                },
                "type": "object",
                "required": [
                  "loc",
                  "msg",
                  "type"
                ],
                "title": "ValidationError"
              },
              "type": "array",
              "title": "Detail"
            }
          },
          "type": "object",
          "title": "HTTPValidationError"
        }
      }
    }
  }
}
~~~

### GET /clinicians/patients/{patient_id}/monitoring-plans

Get Patient Monitoring Plan History

| Parameter | Location | Required | Schema |
|---|---|---|---|
| patient_id | path | True | `{"type": "integer", "title": "Patient Id"}` |

**OpenAPI response definitions:**

~~~json
{
  "200": {
    "description": "Successful Response",
    "content": {
      "application/json": {
        "schema": {}
      }
    }
  },
  "401": {
    "description": "Invalid or expired authentication token"
  },
  "404": {
    "description": "Patient not found"
  },
  "422": {
    "description": "Validation Error",
    "content": {
      "application/json": {
        "schema": {
          "properties": {
            "detail": {
              "items": {
                "properties": {
                  "loc": {
                    "items": {
                      "anyOf": [
                        {
                          "type": "string"
                        },
                        {
                          "type": "integer"
                        }
                      ]
                    },
                    "type": "array",
                    "title": "Location"
                  },
                  "msg": {
                    "type": "string",
                    "title": "Message"
                  },
                  "type": {
                    "type": "string",
                    "title": "Error Type"
                  },
                  "input": {
                    "title": "Input"
                  },
                  "ctx": {
                    "type": "object",
                    "title": "Context"
                  }
                },
                "type": "object",
                "required": [
                  "loc",
                  "msg",
                  "type"
                ],
                "title": "ValidationError"
              },
              "type": "array",
              "title": "Detail"
            }
          },
          "type": "object",
          "title": "HTTPValidationError"
        }
      }
    }
  }
}
~~~

### POST /clinicians/patients/{patient_id}/monitoring-plans/{plan_id}/schedules

Create Patient Monitoring Schedule

| Parameter | Location | Required | Schema |
|---|---|---|---|
| patient_id | path | True | `{"type": "integer", "title": "Patient Id"}` |
| plan_id | path | True | `{"type": "integer", "title": "Plan Id"}` |

**Request body:**

~~~json
{
  "required": true,
  "content": {
    "application/json": {
      "schema": {
        "properties": {
          "vital_type_id": {
            "type": "integer",
            "maximum": 9.0,
            "minimum": 1.0,
            "title": "Vital Type Id"
          },
          "frequency_type": {
            "type": "string",
            "enum": [
              "DAILY",
              "SPECIFIC_DAYS",
              "INTERVAL"
            ],
            "title": "Frequency Type"
          },
          "scheduled_time": {
            "anyOf": [
              {
                "type": "string",
                "format": "time"
              },
              {
                "type": "null"
              }
            ],
            "title": "Scheduled Time"
          },
          "days_of_week": {
            "anyOf": [
              {
                "items": {
                  "type": "integer"
                },
                "type": "array"
              },
              {
                "type": "null"
              }
            ],
            "title": "Days Of Week"
          },
          "interval_minutes": {
            "anyOf": [
              {
                "type": "integer",
                "maximum": 2147483647.0,
                "exclusiveMinimum": 0.0
              },
              {
                "type": "null"
              }
            ],
            "title": "Interval Minutes"
          },
          "grace_period_minutes": {
            "type": "integer",
            "maximum": 2147483647.0,
            "minimum": 0.0,
            "title": "Grace Period Minutes",
            "default": 30
          },
          "escalation_delay_minutes": {
            "anyOf": [
              {
                "type": "integer",
                "maximum": 2147483647.0,
                "exclusiveMinimum": 0.0
              },
              {
                "type": "null"
              }
            ],
            "title": "Escalation Delay Minutes"
          },
          "expected_source": {
            "type": "string",
            "enum": [
              "MANUAL",
              "DEVICE"
            ],
            "title": "Expected Source"
          },
          "device_id": {
            "anyOf": [
              {
                "type": "integer",
                "maximum": 9.223372036854776e+18,
                "exclusiveMinimum": 0.0
              },
              {
                "type": "null"
              }
            ],
            "title": "Device Id"
          }
        },
        "additionalProperties": false,
        "type": "object",
        "required": [
          "vital_type_id",
          "frequency_type",
          "expected_source"
        ],
        "title": "MonitoringScheduleCreate"
      }
    }
  }
}
~~~

**OpenAPI response definitions:**

~~~json
{
  "201": {
    "description": "Successful Response",
    "content": {
      "application/json": {
        "schema": {}
      }
    }
  },
  "422": {
    "description": "Validation Error",
    "content": {
      "application/json": {
        "schema": {
          "properties": {
            "detail": {
              "items": {
                "properties": {
                  "loc": {
                    "items": {
                      "anyOf": [
                        {
                          "type": "string"
                        },
                        {
                          "type": "integer"
                        }
                      ]
                    },
                    "type": "array",
                    "title": "Location"
                  },
                  "msg": {
                    "type": "string",
                    "title": "Message"
                  },
                  "type": {
                    "type": "string",
                    "title": "Error Type"
                  },
                  "input": {
                    "title": "Input"
                  },
                  "ctx": {
                    "type": "object",
                    "title": "Context"
                  }
                },
                "type": "object",
                "required": [
                  "loc",
                  "msg",
                  "type"
                ],
                "title": "ValidationError"
              },
              "type": "array",
              "title": "Detail"
            }
          },
          "type": "object",
          "title": "HTTPValidationError"
        }
      }
    }
  }
}
~~~

### GET /clinicians/patients/{patient_id}/monitoring-plans/{plan_id}/schedules

Get Patient Monitoring Plan Schedules

| Parameter | Location | Required | Schema |
|---|---|---|---|
| patient_id | path | True | `{"type": "integer", "title": "Patient Id"}` |
| plan_id | path | True | `{"type": "integer", "title": "Plan Id"}` |

**OpenAPI response definitions:**

~~~json
{
  "200": {
    "description": "Successful Response",
    "content": {
      "application/json": {
        "schema": {}
      }
    }
  },
  "422": {
    "description": "Validation Error",
    "content": {
      "application/json": {
        "schema": {
          "properties": {
            "detail": {
              "items": {
                "properties": {
                  "loc": {
                    "items": {
                      "anyOf": [
                        {
                          "type": "string"
                        },
                        {
                          "type": "integer"
                        }
                      ]
                    },
                    "type": "array",
                    "title": "Location"
                  },
                  "msg": {
                    "type": "string",
                    "title": "Message"
                  },
                  "type": {
                    "type": "string",
                    "title": "Error Type"
                  },
                  "input": {
                    "title": "Input"
                  },
                  "ctx": {
                    "type": "object",
                    "title": "Context"
                  }
                },
                "type": "object",
                "required": [
                  "loc",
                  "msg",
                  "type"
                ],
                "title": "ValidationError"
              },
              "type": "array",
              "title": "Detail"
            }
          },
          "type": "object",
          "title": "HTTPValidationError"
        }
      }
    }
  }
}
~~~

### PATCH /clinicians/patients/{patient_id}/monitoring-plans/{plan_id}/schedules/{schedule_id}

Update Patient Monitoring Schedule

| Parameter | Location | Required | Schema |
|---|---|---|---|
| patient_id | path | True | `{"type": "integer", "title": "Patient Id"}` |
| plan_id | path | True | `{"type": "integer", "title": "Plan Id"}` |
| schedule_id | path | True | `{"type": "integer", "title": "Schedule Id"}` |

**Request body:**

~~~json
{
  "required": true,
  "content": {
    "application/json": {
      "schema": {
        "properties": {
          "frequency_type": {
            "anyOf": [
              {
                "type": "string",
                "enum": [
                  "DAILY",
                  "SPECIFIC_DAYS",
                  "INTERVAL"
                ]
              },
              {
                "type": "null"
              }
            ],
            "title": "Frequency Type"
          },
          "scheduled_time": {
            "anyOf": [
              {
                "type": "string",
                "format": "time"
              },
              {
                "type": "null"
              }
            ],
            "title": "Scheduled Time"
          },
          "days_of_week": {
            "anyOf": [
              {
                "items": {
                  "type": "integer"
                },
                "type": "array"
              },
              {
                "type": "null"
              }
            ],
            "title": "Days Of Week"
          },
          "interval_minutes": {
            "anyOf": [
              {
                "type": "integer",
                "maximum": 2147483647.0,
                "exclusiveMinimum": 0.0
              },
              {
                "type": "null"
              }
            ],
            "title": "Interval Minutes"
          },
          "grace_period_minutes": {
            "anyOf": [
              {
                "type": "integer",
                "maximum": 2147483647.0,
                "minimum": 0.0
              },
              {
                "type": "null"
              }
            ],
            "title": "Grace Period Minutes"
          },
          "escalation_delay_minutes": {
            "anyOf": [
              {
                "type": "integer",
                "maximum": 2147483647.0,
                "exclusiveMinimum": 0.0
              },
              {
                "type": "null"
              }
            ],
            "title": "Escalation Delay Minutes"
          },
          "expected_source": {
            "anyOf": [
              {
                "type": "string",
                "enum": [
                  "MANUAL",
                  "DEVICE"
                ]
              },
              {
                "type": "null"
              }
            ],
            "title": "Expected Source"
          },
          "device_id": {
            "anyOf": [
              {
                "type": "integer",
                "maximum": 9.223372036854776e+18,
                "exclusiveMinimum": 0.0
              },
              {
                "type": "null"
              }
            ],
            "title": "Device Id"
          },
          "schedule_status": {
            "anyOf": [
              {
                "type": "string",
                "enum": [
                  "ACTIVE",
                  "PAUSED",
                  "ENDED"
                ]
              },
              {
                "type": "null"
              }
            ],
            "title": "Schedule Status"
          }
        },
        "additionalProperties": false,
        "type": "object",
        "title": "MonitoringScheduleUpdate"
      }
    }
  }
}
~~~

**OpenAPI response definitions:**

~~~json
{
  "200": {
    "description": "Successful Response",
    "content": {
      "application/json": {
        "schema": {}
      }
    }
  },
  "422": {
    "description": "Validation Error",
    "content": {
      "application/json": {
        "schema": {
          "properties": {
            "detail": {
              "items": {
                "properties": {
                  "loc": {
                    "items": {
                      "anyOf": [
                        {
                          "type": "string"
                        },
                        {
                          "type": "integer"
                        }
                      ]
                    },
                    "type": "array",
                    "title": "Location"
                  },
                  "msg": {
                    "type": "string",
                    "title": "Message"
                  },
                  "type": {
                    "type": "string",
                    "title": "Error Type"
                  },
                  "input": {
                    "title": "Input"
                  },
                  "ctx": {
                    "type": "object",
                    "title": "Context"
                  }
                },
                "type": "object",
                "required": [
                  "loc",
                  "msg",
                  "type"
                ],
                "title": "ValidationError"
              },
              "type": "array",
              "title": "Detail"
            }
          },
          "type": "object",
          "title": "HTTPValidationError"
        }
      }
    }
  }
}
~~~

### GET /clinicians/patients/{patient_id}/monitoring-schedules

Get Patient Monitoring Schedules

| Parameter | Location | Required | Schema |
|---|---|---|---|
| patient_id | path | True | `{"type": "integer", "title": "Patient Id"}` |

**OpenAPI response definitions:**

~~~json
{
  "200": {
    "description": "Successful Response",
    "content": {
      "application/json": {
        "schema": {}
      }
    }
  },
  "422": {
    "description": "Validation Error",
    "content": {
      "application/json": {
        "schema": {
          "properties": {
            "detail": {
              "items": {
                "properties": {
                  "loc": {
                    "items": {
                      "anyOf": [
                        {
                          "type": "string"
                        },
                        {
                          "type": "integer"
                        }
                      ]
                    },
                    "type": "array",
                    "title": "Location"
                  },
                  "msg": {
                    "type": "string",
                    "title": "Message"
                  },
                  "type": {
                    "type": "string",
                    "title": "Error Type"
                  },
                  "input": {
                    "title": "Input"
                  },
                  "ctx": {
                    "type": "object",
                    "title": "Context"
                  }
                },
                "type": "object",
                "required": [
                  "loc",
                  "msg",
                  "type"
                ],
                "title": "ValidationError"
              },
              "type": "array",
              "title": "Detail"
            }
          },
          "type": "object",
          "title": "HTTPValidationError"
        }
      }
    }
  }
}
~~~

### GET /clinicians/patients/{patient_id}/vitals

Get Patient Vital History

| Parameter | Location | Required | Schema |
|---|---|---|---|
| patient_id | path | True | `{"type": "integer", "title": "Patient Id"}` |
| limit | query | False | `{"type": "integer", "maximum": 100, "minimum": 1, "default": 50, "title": "Limit"}` |
| cursor | query | False | `{"anyOf": [{"type": "string", "maxLength": 256}, {"type": "null"}], "title": "Cursor"}` |
| vital_type_id | query | False | `{"anyOf": [{"type": "integer", "maximum": 9, "minimum": 1}, {"type": "null"}], "title": "Vital Type Id"}` |
| recorded_from | query | False | `{"anyOf": [{"type": "string", "format": "date-time"}, {"type": "null"}], "title": "Recorded From"}` |
| recorded_to | query | False | `{"anyOf": [{"type": "string", "format": "date-time"}, {"type": "null"}], "title": "Recorded To"}` |
| measurement_from | query | False | `{"anyOf": [{"type": "string", "format": "date"}, {"type": "null"}], "title": "Measurement From"}` |
| measurement_to | query | False | `{"anyOf": [{"type": "string", "format": "date"}, {"type": "null"}], "title": "Measurement To"}` |

**OpenAPI response definitions:**

~~~json
{
  "200": {
    "description": "Successful Response",
    "content": {
      "application/json": {
        "schema": {}
      }
    }
  },
  "422": {
    "description": "Validation Error",
    "content": {
      "application/json": {
        "schema": {
          "properties": {
            "detail": {
              "items": {
                "properties": {
                  "loc": {
                    "items": {
                      "anyOf": [
                        {
                          "type": "string"
                        },
                        {
                          "type": "integer"
                        }
                      ]
                    },
                    "type": "array",
                    "title": "Location"
                  },
                  "msg": {
                    "type": "string",
                    "title": "Message"
                  },
                  "type": {
                    "type": "string",
                    "title": "Error Type"
                  },
                  "input": {
                    "title": "Input"
                  },
                  "ctx": {
                    "type": "object",
                    "title": "Context"
                  }
                },
                "type": "object",
                "required": [
                  "loc",
                  "msg",
                  "type"
                ],
                "title": "ValidationError"
              },
              "type": "array",
              "title": "Detail"
            }
          },
          "type": "object",
          "title": "HTTPValidationError"
        }
      }
    }
  }
}
~~~

### GET /clinicians/patients/{patient_id}/vitals/{reading_id}

Get Patient Vital Reading

| Parameter | Location | Required | Schema |
|---|---|---|---|
| patient_id | path | True | `{"type": "integer", "title": "Patient Id"}` |
| reading_id | path | True | `{"type": "integer", "title": "Reading Id"}` |

**OpenAPI response definitions:**

~~~json
{
  "200": {
    "description": "Successful Response",
    "content": {
      "application/json": {
        "schema": {}
      }
    }
  },
  "422": {
    "description": "Validation Error",
    "content": {
      "application/json": {
        "schema": {
          "properties": {
            "detail": {
              "items": {
                "properties": {
                  "loc": {
                    "items": {
                      "anyOf": [
                        {
                          "type": "string"
                        },
                        {
                          "type": "integer"
                        }
                      ]
                    },
                    "type": "array",
                    "title": "Location"
                  },
                  "msg": {
                    "type": "string",
                    "title": "Message"
                  },
                  "type": {
                    "type": "string",
                    "title": "Error Type"
                  },
                  "input": {
                    "title": "Input"
                  },
                  "ctx": {
                    "type": "object",
                    "title": "Context"
                  }
                },
                "type": "object",
                "required": [
                  "loc",
                  "msg",
                  "type"
                ],
                "title": "ValidationError"
              },
              "type": "array",
              "title": "Detail"
            }
          },
          "type": "object",
          "title": "HTTPValidationError"
        }
      }
    }
  }
}
~~~

### GET /patients/me/devices

Get My Devices

**OpenAPI response definitions:**

~~~json
{
  "200": {
    "description": "Successful Response",
    "content": {
      "application/json": {
        "schema": {}
      }
    }
  },
  "401": {
    "description": "Invalid or expired authentication token"
  }
}
~~~

### GET /patients/me/devices/{device_id}/status-history

Get My Device Status History

| Parameter | Location | Required | Schema |
|---|---|---|---|
| device_id | path | True | `{"type": "integer", "title": "Device Id"}` |
| limit | query | False | `{"type": "integer", "maximum": 100, "minimum": 1, "default": 50, "title": "Limit"}` |
| offset | query | False | `{"type": "integer", "minimum": 0, "default": 0, "title": "Offset"}` |

**OpenAPI response definitions:**

~~~json
{
  "200": {
    "description": "Successful Response",
    "content": {
      "application/json": {
        "schema": {}
      }
    }
  },
  "401": {
    "description": "Invalid or expired authentication token"
  },
  "404": {
    "description": "Device not found"
  },
  "422": {
    "description": "Validation Error",
    "content": {
      "application/json": {
        "schema": {
          "properties": {
            "detail": {
              "items": {
                "properties": {
                  "loc": {
                    "items": {
                      "anyOf": [
                        {
                          "type": "string"
                        },
                        {
                          "type": "integer"
                        }
                      ]
                    },
                    "type": "array",
                    "title": "Location"
                  },
                  "msg": {
                    "type": "string",
                    "title": "Message"
                  },
                  "type": {
                    "type": "string",
                    "title": "Error Type"
                  },
                  "input": {
                    "title": "Input"
                  },
                  "ctx": {
                    "type": "object",
                    "title": "Context"
                  }
                },
                "type": "object",
                "required": [
                  "loc",
                  "msg",
                  "type"
                ],
                "title": "ValidationError"
              },
              "type": "array",
              "title": "Detail"
            }
          },
          "type": "object",
          "title": "HTTPValidationError"
        }
      }
    }
  }
}
~~~

### GET /patients/me/monitoring-adherence

Get My Monitoring Adherence

| Parameter | Location | Required | Schema |
|---|---|---|---|
| from_date | query | False | `{"anyOf": [{"type": "string", "format": "date"}, {"type": "null"}], "title": "From Date"}` |
| to_date | query | False | `{"anyOf": [{"type": "string", "format": "date"}, {"type": "null"}], "title": "To Date"}` |
| vital_type_id | query | False | `{"anyOf": [{"type": "integer", "maximum": 9, "minimum": 1}, {"type": "null"}], "title": "Vital Type Id"}` |

**OpenAPI response definitions:**

~~~json
{
  "200": {
    "description": "Successful Response",
    "content": {
      "application/json": {
        "schema": {}
      }
    }
  },
  "422": {
    "description": "Validation Error",
    "content": {
      "application/json": {
        "schema": {
          "properties": {
            "detail": {
              "items": {
                "properties": {
                  "loc": {
                    "items": {
                      "anyOf": [
                        {
                          "type": "string"
                        },
                        {
                          "type": "integer"
                        }
                      ]
                    },
                    "type": "array",
                    "title": "Location"
                  },
                  "msg": {
                    "type": "string",
                    "title": "Message"
                  },
                  "type": {
                    "type": "string",
                    "title": "Error Type"
                  },
                  "input": {
                    "title": "Input"
                  },
                  "ctx": {
                    "type": "object",
                    "title": "Context"
                  }
                },
                "type": "object",
                "required": [
                  "loc",
                  "msg",
                  "type"
                ],
                "title": "ValidationError"
              },
              "type": "array",
              "title": "Detail"
            }
          },
          "type": "object",
          "title": "HTTPValidationError"
        }
      }
    }
  }
}
~~~

### GET /patients/me/monitoring-occurrences

Get My Monitoring Occurrences

| Parameter | Location | Required | Schema |
|---|---|---|---|
| from_date | query | False | `{"anyOf": [{"type": "string", "format": "date"}, {"type": "null"}], "title": "From Date"}` |
| to_date | query | False | `{"anyOf": [{"type": "string", "format": "date"}, {"type": "null"}], "title": "To Date"}` |
| vital_type_id | query | False | `{"anyOf": [{"type": "integer", "maximum": 9, "minimum": 1}, {"type": "null"}], "title": "Vital Type Id"}` |
| status | query | False | `{"anyOf": [{"enum": ["PENDING", "COMPLETED", "MISSED", "CANCELLED"], "type": "string"}, {"type": "null"}], "title": "Status"}` |
| limit | query | False | `{"type": "integer", "maximum": 100, "minimum": 1, "default": 50, "title": "Limit"}` |
| offset | query | False | `{"type": "integer", "maximum": 2147483647, "minimum": 0, "default": 0, "title": "Offset"}` |

**OpenAPI response definitions:**

~~~json
{
  "200": {
    "description": "Successful Response",
    "content": {
      "application/json": {
        "schema": {}
      }
    }
  },
  "422": {
    "description": "Validation Error",
    "content": {
      "application/json": {
        "schema": {
          "properties": {
            "detail": {
              "items": {
                "properties": {
                  "loc": {
                    "items": {
                      "anyOf": [
                        {
                          "type": "string"
                        },
                        {
                          "type": "integer"
                        }
                      ]
                    },
                    "type": "array",
                    "title": "Location"
                  },
                  "msg": {
                    "type": "string",
                    "title": "Message"
                  },
                  "type": {
                    "type": "string",
                    "title": "Error Type"
                  },
                  "input": {
                    "title": "Input"
                  },
                  "ctx": {
                    "type": "object",
                    "title": "Context"
                  }
                },
                "type": "object",
                "required": [
                  "loc",
                  "msg",
                  "type"
                ],
                "title": "ValidationError"
              },
              "type": "array",
              "title": "Detail"
            }
          },
          "type": "object",
          "title": "HTTPValidationError"
        }
      }
    }
  }
}
~~~

### GET /patients/me/monitoring-plan

Get My Monitoring Plan

**OpenAPI response definitions:**

~~~json
{
  "200": {
    "description": "Successful Response",
    "content": {
      "application/json": {
        "schema": {}
      }
    }
  },
  "401": {
    "description": "Invalid or expired authentication token"
  },
  "404": {
    "description": "No active monitoring plan found"
  }
}
~~~

### GET /patients/me/monitoring-schedules

Get My Monitoring Schedules

**OpenAPI response definitions:**

~~~json
{
  "200": {
    "description": "Successful Response",
    "content": {
      "application/json": {
        "schema": {}
      }
    }
  },
  "401": {
    "description": "Invalid or expired authentication token"
  }
}
~~~

### POST /patients/me/vitals

Creates a reading for the authenticated patient. Set `vital_type_id` and provide a timezone-aware `recorded_at` through the current time. `source` defaults to `MANUAL`. For `DEVICE`, provide the ID of an existing compatible device registered to that patient. Manual entries omit `device_id`. Newly registered patients can submit manual entries. Device registration and assignment are outside this API.

Supported bounds are inclusive application input limits. They are separate from clinician-defined alert thresholds.

| Vital type ID | Measurement | Required value |
| ---: | --- | --- |
| 1 | Blood Pressure | `blood_pressure` with integer systolic 40–300 and diastolic 20–200 mmHg. Systolic must exceed diastolic. |
| 2 | Heart Rate | `numeric_value` 20–300 bpm |
| 3 | SpO₂ | `numeric_value` 1–100% |
| 4 | Blood Glucose | Either `numeric_value` 10–1000 mg/dL or `raw_value` of `HI` or `LO` |
| 5 | Body Temperature | `numeric_value` 25–45 °C |
| 6 | Body Weight | `numeric_value` 1–500 kg |
| 7 | Respiratory Rate | `numeric_value` 1–100 breaths/min |
| 8 | Steps | `steps` with integer `total_steps` from 0 to 100,000, finite `activity_date` through today's UTC date, and `completeness_status` of `PARTIAL` or `COMPLETE`. Optional `activity_type` is `WALKING`, `RUNNING`, or `MIXED`. |
| 9 | Sleep | `sleep` with ordered timezone-aware `sleep_start` and `sleep_end` through the current instant, spanning 1–1,440 actual elapsed minutes. Optional `session_type` is `NIGHT` or `NAP`. Optional `interruption_details` is a JSON object with finite values. |

Scalar numeric values support up to two decimal places and must be finite. Structured measurements omit scalar and raw values. Up to three context entries are allowed, with no repeated context type. Available contexts depend on the measurement.

Example request for a manual heart rate reading. Replace the recorded timestamp with the actual measurement time for your fixture.

~~~json
{
  "vital_type_id": 2,
  "recorded_at": "2026-12-11T22:19:00Z",
  "source": "MANUAL",
  "numeric_value": 78
}
~~~

Example HTTP 201 response for an eligible reading when patient evaluation is enabled:

~~~json
{
  "reading_id": 123,
  "message": "Vital reading created successfully",
  "evaluation_status": "completed"
}
~~~

`evaluation_status` is `completed` or `pending` for eligible clinical submissions with evaluation enabled. It is omitted for wellness readings or with evaluation disabled. A pending job can retry after the reading commits, and completed includes a successful evaluation that found no rule match. The [clinical runbook](clinical_runbook.md#automatic-evaluation-of-patient-api-submissions) describes the scope and retry behavior.

HTTP 422 request-validation errors report safe field locations, messages and error types in `detail` without echoing the invalid raw input. Route-level input checks may return a descriptive string in `detail`. Database integrity conflicts return HTTP 409. Rejected request validation creates no reading or evaluator job.

### GET /patients/me/vitals

Get Vital Reading History

| Parameter | Location | Required | Schema |
|---|---|---|---|
| limit | query | False | `{"type": "integer", "maximum": 100, "minimum": 1, "default": 50, "title": "Limit"}` |
| cursor | query | False | `{"anyOf": [{"type": "string", "maxLength": 256}, {"type": "null"}], "title": "Cursor"}` |
| vital_type_id | query | False | `{"anyOf": [{"type": "integer", "maximum": 9, "minimum": 1}, {"type": "null"}], "title": "Vital Type Id"}` |
| recorded_from | query | False | `{"anyOf": [{"type": "string", "format": "date-time"}, {"type": "null"}], "title": "Recorded From"}` |
| recorded_to | query | False | `{"anyOf": [{"type": "string", "format": "date-time"}, {"type": "null"}], "title": "Recorded To"}` |
| measurement_from | query | False | `{"anyOf": [{"type": "string", "format": "date"}, {"type": "null"}], "title": "Measurement From"}` |
| measurement_to | query | False | `{"anyOf": [{"type": "string", "format": "date"}, {"type": "null"}], "title": "Measurement To"}` |

**OpenAPI response definitions:**

~~~json
{
  "200": {
    "description": "Successful Response",
    "content": {
      "application/json": {
        "schema": {}
      }
    }
  },
  "422": {
    "description": "Validation Error",
    "content": {
      "application/json": {
        "schema": {
          "properties": {
            "detail": {
              "items": {
                "properties": {
                  "loc": {
                    "items": {
                      "anyOf": [
                        {
                          "type": "string"
                        },
                        {
                          "type": "integer"
                        }
                      ]
                    },
                    "type": "array",
                    "title": "Location"
                  },
                  "msg": {
                    "type": "string",
                    "title": "Message"
                  },
                  "type": {
                    "type": "string",
                    "title": "Error Type"
                  },
                  "input": {
                    "title": "Input"
                  },
                  "ctx": {
                    "type": "object",
                    "title": "Context"
                  }
                },
                "type": "object",
                "required": [
                  "loc",
                  "msg",
                  "type"
                ],
                "title": "ValidationError"
              },
              "type": "array",
              "title": "Detail"
            }
          },
          "type": "object",
          "title": "HTTPValidationError"
        }
      }
    }
  }
}
~~~

### GET /patients/me/vitals/{reading_id}

Get Vital Reading

| Parameter | Location | Required | Schema |
|---|---|---|---|
| reading_id | path | True | `{"type": "integer", "title": "Reading Id"}` |

**OpenAPI response definitions:**

~~~json
{
  "200": {
    "description": "Successful Response",
    "content": {
      "application/json": {
        "schema": {}
      }
    }
  },
  "404": {
    "description": "Vital reading not found"
  },
  "422": {
    "description": "Validation Error",
    "content": {
      "application/json": {
        "schema": {
          "properties": {
            "detail": {
              "items": {
                "properties": {
                  "loc": {
                    "items": {
                      "anyOf": [
                        {
                          "type": "string"
                        },
                        {
                          "type": "integer"
                        }
                      ]
                    },
                    "type": "array",
                    "title": "Location"
                  },
                  "msg": {
                    "type": "string",
                    "title": "Message"
                  },
                  "type": {
                    "type": "string",
                    "title": "Error Type"
                  },
                  "input": {
                    "title": "Input"
                  },
                  "ctx": {
                    "type": "object",
                    "title": "Context"
                  }
                },
                "type": "object",
                "required": [
                  "loc",
                  "msg",
                  "type"
                ],
                "title": "ValidationError"
              },
              "type": "array",
              "title": "Detail"
            }
          },
          "type": "object",
          "title": "HTTPValidationError"
        }
      }
    }
  }
}
~~~

## 4. Monitoring Occurrence Response

The occurrence retrieval endpoints return a paginated array.

Returned fields:

| Field | Description |
|---|---|
| occurrence_id | Scheduled occurrence identifier |
| schedule_id | Associated monitoring schedule |
| plan_id | Associated monitoring plan |
| vital_type_id | Required vital type |
| vital_name | Vital measurement name |
| canonical_unit | Standard measurement unit |
| due_at | Scheduled measurement timestamp |
| grace_deadline_at | Measurement grace deadline |
| status | PENDING, COMPLETED, MISSED, or CANCELLED |

Timestamps are timezone-aware.

The default occurrence page size is 50, with a maximum of 100.

Use limit and offset for pagination.

Results are ordered by descending due timestamp and occurrence ID.

The occurrence endpoints support date-range, vital-type,
and status filters.

## 5. Adherence Response

Example response from the verified integration fixtures:

~~~json
{
  "from_date": "2026-11-08",
  "to_date": "2026-12-07",
  "completed": 1,
  "missed": 8,
  "pending_due": 0,
  "evaluated": 9,
  "percentage": 11.11
}
~~~

Evaluated = Completed + Missed.

Percentage = 100 * Completed / Evaluated.

When evaluated is zero, percentage is null.

Pending due occurrences are reported separately.
Cancelled occurrences are excluded.

Adherence supports an optional vital-type filter.

## 6. Date and Filtering Rules

- Dates use YYYY-MM-DD format and UTC calendar boundaries.
- Supply both from_date and to_date, or neither.
- Maximum date range: 366 inclusive calendar days.
- Default adherence range: previous 29 days through today.
- Default occurrence range: previous 29 days through seven days ahead.
- Future adherence dates are not permitted.
- Occurrence retrieval supports future scheduled events.
- Supported vital type identifiers are 1 through 9.

## 7. Authorization and Error Handling

For the occurrence and adherence retrieval endpoints:

| HTTP status | Meaning |
|---|---|
| 200 | Successful retrieval |
| 401 | Missing authentication or incorrect user role |
| 404 | Patient unavailable to the requesting clinician |
| 422 | Invalid query parameters |

Frontend clients should handle loading, empty, error,
and successful response states separately.

A null adherence percentage should be displayed as
unavailable or not yet evaluated, rather than 0 percent.

## 8. Frontend Integration Guidelines

- Use the existing authenticated API client.
- Do not expose database credentials in frontend code.
- Retrieve patient-specific data using the selected patient ID
  within the clinician workspace.
- Refresh monitoring information after successful plan or
  schedule modifications.
- Do not assume that newly configured schedules immediately
  have generated occurrences before the worker executes.
- Treat occurrence status and matched readings as
  system-managed information.
- Do not provide manual controls to mark occurrences completed
  or missed.
- Preserve existing patient portal and clinical workflow designs.

## 9. Verification

- 149 targeted permanent backend regression tests passed.
- 49 authenticated monitoring retrieval integration checks passed.
- Patient and assigned clinician occurrence results agreed.
- Patient and assigned clinician adherence results agreed.
- Dedicated adherence calculations matched the patient dashboard.
- Fresh database schema installation succeeded.

See monitoring_implementation.md for database design,
lifecycle verification, security, performance, and limitations.

The OpenAPI contracts describe the implemented routes and
declared request schemas. Response descriptions in Sections
4 and 5 supplement endpoints without explicit response models.

Clinician frontend integration remains a separate verification
activity.
