# Filling a form with Writing Hand

Choose **Fill a form** in the studio or visit [/forms](http://127.0.0.1:8765/forms) on the default local server. The form editor runs on the same computer as the studio. It makes a downloadable copy and never submits anything.

## First use

1. Enroll a writer in the main studio. For names, numbers, IDs, dates and email addresses, include the personal letter calibration sheet. Write all digits, upper and lower case letters, dot, comma, slash, hyphen and @ in their cells. A few word crops cannot reliably supply every symbol.
2. Open the form editor and choose an unsigned PDF, screenshot, scan or upright photograph. The editor accepts PNG, JPEG, TIFF and WebP images. Use a clear, evenly lit page. One file can contain up to 10 pages. The individual upload limit is 24 MB. The combined request limit is 36 MB.
3. Check each highlighted area. The automatic detector uses local OCR, lines, grid intersections, blank areas and PDF widget names. Open **Instructions and source text** to see what it read. Slightly tilted sheets are straightened for detection while the exported page keeps its original orientation.
4. Choose the writer and provide information. For example, “My name is Mira Rao, my roll number is 24CS017 and my branch is CSE.” For unusual labels, use one line for each exact field label followed by an equals sign and the value. Choose **Match details to fields**.
5. Add receipts or supporting documents. Review the extracted text in the expandable file panels. Use a separate file or page per payment when possible. Each transaction needs a fee type to select a row. Select the type manually if the receipt does not identify tuition, hostel or mess. Edit the amount, transaction ID, payment date and method, then choose **Apply payment edits**. Matching details again rebuilds the suggestions from the provided information. Direct edits in the field list remain in place.
6. Missing entries stay blank. Compare the source records with the suggestions and check payment options. Unused transaction rows may stay empty. The editor flags ambiguous amounts, duplicate transaction IDs and non-success payment status. Always verify status with your own records.
7. Choose **Preview handwriting**. The default uses your enrolled crops or calibration letters. If no calibration exists, it tries to separate letters from your samples. Inspect derived letters carefully. Missing letters produce an error. Available alternatives include local DiffBrush and explicitly selected printed text. Neural rendering is slower and may add or omit characters. A mismatch or unavailable recognizer requires a separate visual check.
8. Click a guide to select it. Drag to move, drag the corner to resize, or enter exact coordinates. **Regenerate** affects only the selected entry. Use **+ Field** or **+ Tick** to draw missed regions. For a screenshot with printed payment methods, verify the tick is over the intended option. Use **Remove** for a false positive.
9. Review all pages. Approval hides the guides. Choose **Export PDF** for the document or **Page PNG** for the current page. Sign and complete any declarations personally after review.

## Storage and limits

**Saved details** encrypts the contents of the details box for the selected writer with a key derived from a passphrase using scrypt and a random salt. The password is required to read or replace the saved record. There is no passphrase recovery. This controls only the saved details record. Existing handwriting profiles, open previews, downloaded files and backups have separate storage. Avoid including receipts or sensitive information you do not want saved in the details box. Delete saved details from the editor or remove the writer to delete the associated record.

Uploaded forms, receipt text and rendered layers are handled per request and in the open tab. They are not saved as drafts. Export before reloading or leaving the page. Starting a different server session invalidates previously issued preview tokens. The editor rechecks the document hash, preview signatures, bounds and review flags before exporting.

The detector uses English label aliases and local parsing. It cannot understand every possible instruction or infer a missing fact. Decorative layouts, heavy perspective, poor contrast, different languages and unusual table headers may need manual placement. Always check existing ink and protected areas. The editor recognizes common English signature, declaration, eligibility and approval labels and leaves them alone. It does not create signatures or give consent.

For ordinary PDFs the original page content remains in the document with an additional transparent drawing layer. Standard upright text widgets retain editable values and appearance streams. Checkboxes use the original PDF's on state. Complex shared widgets, locked fields, signed or encrypted PDFs, rotated widgets and specialized dynamic forms have limitations. Use an unsigned copy when appropriate. A PNG represents the page visually and has no editable fields. A low-resolution screenshot remains limited by its source detail.

## Verification

The semester-fee screenshot produced eight student fields, six payment options and fifteen transaction cells. A browser test with a synthetic calibration sheet and four fictional receipts populated 21 entries and left one unused tuition row blank. The scholarship question and declaration remained untouched. The same detector found 29 targets on a three-degree rotated copy. These checks cover this example and do not establish accuracy on unrelated forms.

Run the focused tests with `.venv/Scripts/python.exe -m unittest discover -s tests -p test_forms.py` from the project root.
