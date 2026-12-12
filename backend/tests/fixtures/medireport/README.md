# MediReport (CityCare Diagnostics)

A small patient portal where patients list and download their lab reports.

    pip install -r requirements.txt
    uvicorn app.main:app --reload        # http://127.0.0.1:8000/docs
    pytest -q                            # 5 tests, all pass

Endpoints (the patient is identified by the `X-Patient-Id` header):

* `GET /patients/{id}/reports` - list your reports
* `GET /reports/{report_id}/download` - download a report as text
