# V142 — Source-corrected export without rewriting frozen V1

Business fix: the historical exporter defaulted to the committed V1 artifact path and could overwrite it while regenerating data. It now targets new local private paths under `.local-audit`; it refuses explicit paths that equal the three frozen source/taxonomy artifacts, collisions, existing destinations and symlinks. Outputs are created exclusively as private 0600 files. All three source reads/serializations complete before writing.

The source XLSB confirms not only submission H/S/V, but four other duplicated `db.ktra` header groups: `Ngày T. định` T/W, `Thẩm định HSĐK` AL/AT, `Cấp CC` AR/BA and `Cấp ĐĐK` AS/BB. The header plan checks their coordinate positions before any new source export; they retain column-qualified keys, not invented aliases. The first occurrence in the last three groups is a time/duration and the last is a workflow status; they must never overwrite each other.

A corrected core export still requires Windows Excel COM and verified authoritative source XLSB; it has not run on the VM, and no rehearsal writes or repairs are authorized. The user's separately extracted V2 coordinate-evidence JSON is an offline evidence subset, not a replacement for a full seven-sheet export. V1 hashes and all 87 private campaign artifacts remain unchanged. No merge or deploy.
