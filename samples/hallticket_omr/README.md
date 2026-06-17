# Hall Ticket OMR — template & config

Calibrated OMRChecker files for the "ANSWER SHEET" hall-ticket form (7-digit
Hall Ticket grid + 100 questions × A–E).

## Files
- `template.json` — sheet layout (Hall Ticket block + 3 answer blocks)
- `config.json` — processing/tuning settings (auto_align on, headless-safe)
- `calibration_overlay.png` — the detected grid drawn on the sample scan (proof)

## Output columns
`HallTicketNo`, `q1` … `q100`

## How to use in the web app
1. Log in, create a new batch.
2. Upload the **answer-side** scan image(s) + `template.json` + `config.json`.
   (evaluation.json optional, only if you want auto-grading against a key.)
3. Process and download the CSV.

## IMPORTANT — input format
This template is calibrated for **flatbed scans of the answer side**, framed like
the validated sample (landscape, the printed sheet filling the frame; the sample
was 2336×1704 px). Keep scans consistent:

- **Use a flatbed scanner**, not a phone photo. `CropPage` auto-crop is **not**
  used here: a white sheet on a white scanner bed has no detectable page edge,
  and phone photos add perspective tilt that breaks a fixed grid. `auto_align`
  (enabled in `config.json`) absorbs only **small** shifts.
- Scan the sheet in the **same orientation/position** each time. Differently
  framed scans (large margin differences, rotation) will misalign.
- Any resolution is fine — images are rescaled to the template's page size —
  as long as the framing/aspect is consistent.

## Validated result
On the sample filled scan, the web app read **HallTicketNo = 4567890** and the
marked answers correctly (Q1=A, Q7=B, Q10=C, Q19=A, Q29=E, Q35=C, Q40=D, Q49=B,
Q64=B, Q67=B, Q72=C, Q87=A, Q96=E), with no multi-mark errors.

## If you later switch to phone photos
You'd need marker-based cropping (`CropOnMarkers`, using the sheet's black corner
squares), which requires uploading a marker reference image — a web-app
enhancement that isn't built yet. Ask to add it if needed.
