# Candidate detector and evidence contract

Tracefield inventories patterns in bounded, explicitly uploaded flat snapshots. It does not certify that all personal data was found, that an identity was issued or that a dataset is safe to disclose. A false positive or false negative is possible. There is no cloud/object-storage/on-prem database connector, OCR, unstructured-document classifier, identity-verification service or enterprise DLP policy engine in this release.

| Rule | Implemented observation | Limit |
| --- | --- | --- |
| Email | Bounded ASCII email-shaped text | No internationalized-address, deliverability or ownership verification |
| PAN shape | Five uppercase letters, four digits, one uppercase letter with alphanumeric boundaries | Shape only; no issued PAN, holder or status verification |
| Labelled 12-digit ID | Twelve digits, optionally grouped in fours, in an aadhaar/aadhar-labelled field | Context-dependent candidate; no checksum or UIDAI verification |
| Labelled phone | 7–15 digits in a phone/mobile/telephone-labelled field | No country, number allocation or ownership verification |

The [Income Tax Department](https://traces61contents.tdscpc.gov.in/en/faq-general-pan.html) describes PAN's character structure. [UIDAI](https://www.uidai.gov.in/images/LR_Aadhaar_Handbook_2026.pdf) explicitly distinguishes a twelve-digit number from verified Aadhaar. Tracefield uses patterns to locate review candidates, not those authorities' verification services. Original synthetic examples are not identity records.

## Fingerprints and reuse

The rule hash binds the exact detector and input-adapter source bytes. Cache keys also bind the logical source ID and exact uploaded byte hash. An identical upload does not create another version. Every scan, including a reused result, verifies that the retained input still has its declared hash. Cache payload hashes are checked before reuse. A mismatch is a failure, not a clean inventory.

Only whole matching source versions are reused. A changed file is read again in full; this is not row-level CDC, cloud incremental ingestion or a live database synchronization guarantee. Counts distinguish covered rows/cells (which include reused evidence) from freshly read cells. Timing records are local observations, not comparative benchmarks.

Finding identity uses a private workspace HMAC over source, logical location, rule/adapter fingerprint and exact matched value. A changed value or location yields a new finding. Reordering rows may change locations and finding deltas. This does not track a person across sources or verify a unique identity.

## Privacy and review

All matched values are fully masked in finding records. Raw cell contents remain in private uploaded files, not the masked cache, run register or portable reports. Source names, field names, locations, match lengths and input hashes are metadata; they can still be sensitive. Review notes are operator-provided private text, visible only in the local workspace and excluded from portable reports. There is no encryption-at-rest or hostile-host claim; use an appropriately protected OS account and storage.

A review confirms or dismisses the pattern's relevance. It does not prove identity validity, lawful processing, complete redaction or regulatory compliance. Version checks reject stale decision/source updates. Only complete inventories can export complete-coverage evidence. A process restart retains interruption and never repeats a scan automatically.
