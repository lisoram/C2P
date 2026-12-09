# Sources and how much to trust each part

## Sources used

| source_id | What it gave us | Link |
|---|---|---|
| ISO-513 | the P/M/K/N/S/H groups and colours | BIS copy of ISO 513:2012: https://services.bis.gov.in/tmp/F1PGD16922453_08122023_1.pdf |
| VDI-3323 | material sub-groups 1–41 with hardness / tensile strength, as tabulated by ISCAR | https://www.iscar.com/eCatalog/Ecat/datafileENM/INFO/4714.pdf |
| SANDVIK-2026-02 | 4,772 real tools: ordering codes, ISO 13399 parameters, P-M-K-N-S-H ratings, achievable hole tolerance (TCHA), the ISO 13399 glossary | the uploaded PDF "Latest cutting tools and solutions 2026.02"; online: https://www.sandvik.coromant.com/tools |
| SANDVIK-THREAD-FORMULAS | tap hole size: cutting tap D = TD − TP, forming tap D = TD − TP/2 | https://www.sandvik.coromant.com/en-gb/knowledge/machining-formulas-definitions/threading-formulas-definitions |
| HARTNER-REAMERS | reaming allowance by diameter | https://www.hartner.de/wp-content/uploads/prospekte/en/reibahlen_en.pdf |
| MH-IT-GRADES | IT grade each process can hold (Machinery's Handbook Table 8 / ANSI B4.2) | https://online.flippingbook.com/view/954192180/755 |
| SPRINGER-MACHINING-2025 | rough vs fine turning / boring accuracy and Ra | https://link.springer.com/10.1007/978-3-031-74360-3_6 |
| ISCAR-DRILL-DATA | carbide drill vc and fn by diameter band | https://www.iscar.com/eCatalog/Ecat/datafileENM/INFO/4714.pdf |
| HAAS-ENDMILL-DATA | carbide end mill vc / fz, slotting vs side milling | Haas Tooling HTM end mill PDF (URL in `data_sources`) |
| HAAS-TURNING-DATA | turning vc per ISO / VDI group and grade | Haas Tooling turning insert PDF (URL in `data_sources`) |
| DIN-TOOL-STANDARDS | size series and nominal dimensions: DIN 338, 345, 6537, 6535, 371/376/374, 212, 333, 335, 373, 6527; ISO 1832, 5608 | standards (no free URL) |
| ISO-261-262, ISO-273-4762 | thread pitches, clearance holes, counterbores | standards |
| MATERIAL-EQUIV | EN / AISI / BS970 / JIS equivalents | https://en.wikipedia.com/wiki/EN_10027 and public BS970 equivalence tables |
| LMW-PUBLIC-SPECS | LMW JV 40, SMART XPRS, LL25T L7 specs | DirectIndustry listings (URLs in `data_sources`) |
| GENERIC-VMC-SPEC | "typical 850-class BT40 VMC" profile | CSIR tender spec, Machinery House LG1000 spec sheet |
| C2P-RULES | the feature → operation rule book | built from the capability and tooling sources above |
| C2P-ASSUMPTION | demo shop, demo inventory, values with no single published table | — |

## Confidence by area

| Area | Confidence | Why |
|---|---|---|
| ISO / VDI groups, thread pitches, tap drill sizes, clearance holes | **High** | taken directly from standards; tap drills cross-checked against the Sandvik catalogue (M8 → 6.80, M10 → 8.50) |
| Sandvik tool rows | **High** for numbers, **medium** for 1–2 % of rows | extracted table-by-table; spot-checked against rendered pages (drill p.267, R390 insert p.173). Rows from garbled header cells are listed by `validate_db.py` |
| Generic tool diameters and size series | **High** | standard series plus every tap drill and reamer pre-drill size |
| Generic tool lengths where `dimension_basis = 'nominal_rule'` | **Medium** | rule-based (e.g. LU = 5 × D); manufacturers vary by a few mm |
| Process capability (IT / Ra) | **Medium-high** | handbook ranges; "modern carbide drill = H9" is backed by Sandvik's TCHA column |
| Feature → operation rules | **Medium**: needs a process-engineer review | standard shop practice, but written by us |
| Material equivalents | **High** for EN/AISI, **needs verification** for 18 IS designations | IS numbers for EN19/24/31/353/36, the IS 733 aluminium codes, IS 319 brass |
| Cutting data | **Starting values only** | 220 rows cross-checked against Iscar/Haas ranges; 510 derived or estimated (`confidence` column says which) |
| Machines | **Medium** | real LMW listings, with a few unpublished fields assumed (marked in `note`) |
| Demo shop | **Fake on purpose** | exists only to exercise the statuses |

## About the Sandvik data

The catalogue is AB Sandvik Coromant's copyrighted publication. Using its product data as reference and seed data for a student / competition prototype is reasonable. For a commercial product, get tool data through the manufacturers' official channels instead: Sandvik offers ISO 13399 / GTC data downloads and the CoroPlus Tool Library. The raw extraction in `reference/` is kept so the seed can be rebuilt and audited. Don't redistribute it outside the team.
