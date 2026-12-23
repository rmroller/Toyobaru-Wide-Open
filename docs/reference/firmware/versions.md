# Observed versions and update targets

The registry records what each unit reported. The US bulletin supplies a separate comparison by model year.

## Installed software observed on project units

| Unit | Market / region | HU software version | Toyota Multimedia version | How it was read | Date |
|------|-----------------|---------------------|---------------------------|-----------------|------|
| GR86 (reference unit) | Europe | `TG7CMM130-680` | v11-generation part (TG7 prefix) | HU "System Information" menu + confirmed in DLT (`/0/1/2/HCUSoft/DENSO/MSOC/TG7CMM130-680`) | 2026-12-10 |
| GR86 (collaborator unit A) | unknown (Spanish-language UI) | `T41CMM121-870` | **v10** | Photo of HU "Información del sistema" menu | 2026-12-15 |
| GR86 (project unit, owner) | USA (2023 MY) | `TG1CMM160-770` | **v14** | Physical-unit diagnostic export (System Information + DLT), 2026-12-19 | 2026-12-19 |

## US 2023 diagnostic readout

| Field reported by the unit | Value |
|------|-------|
| System Information / MSOC software | `TG1CMM160-770` [V] |
| Package / Linux component | `TG1CMP160-770` / `TG1CML160-740` [V] |
| QNX / hypervisor component | `TG1CMX140-002` / `TG1CMH140-701` [V] |
| MSOC boot / vehicle CPU | `F11GMA072-281` / `F41CHV081-280` [V] |
| Center information display / touch config | `F41CHC060-580` / `0006` [V] |
| Audio DSP / radio software | `02.27.09` / `06.00.15` [V] |
| SXM | `0B.2E.00` [V] |
| Denso product number | `86201CC660` [V] |
| Ten-digit assembly number | `4687004785` [V] |
| HMI profile | grade **2** / destination **1** / car type **8** [V] |

## US update targets

| US model year | USB v14 target in Table 1 |
|---|---|
| 2022 | T41CMM162-480 |
| 2023–2024 | TG1CMM160-980 |
| 2025 | TJ1CMM040-480 |

Table 2 lists the MY2023–2024 OTA v13-to-v14 transition from TG1CMM150-770 to TG1CMM160-770. The diagnostic readout establishes the installed version. Its delivery method remains unknown. Market and model year are unresolved for the Spanish-language unit. [Toyota T-SB-0110-24 Rev1](bulletins/Toyota-TSB-0110-24-Rev1.pdf)

For each new observation, record the exact string, model year, market, date and source. Keep unknown fields explicit. A second independent reading can corroborate a configuration.
