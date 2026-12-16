# T13 — Verifica dell’MSI x64 della Action

## Esecuzioni di `release.yml`

| Tag | ID della run | Stato | Durata |
|---|---|---|---:|
| `v0.5.0` | [49909076014](https://github.com/dmontebello/MTG.tool/actions/runs/49909076014) | `success` | 4 min 5 s |
| `v0.5.1` | [49925757831](https://github.com/dmontebello/MTG.tool/actions/runs/49925757831) | `success` | 3 min 58 s |

## Asset delle release

| Tag | MSI allegato | Dimensione (byte) |
|---|---|---:|
| [`v0.5.0`](https://github.com/dmontebello/MTG.tool/releases/tag/v0.5.0) | `MTGtool-0.5.0-x64.msi` | 78.381.311 |
| [`v0.5.1`](https://github.com/dmontebello/MTG.tool/releases/tag/v0.5.1) | `MTGtool-0.5.1-x64.msi` | 78.385.499 |

## Estrazione e verifica della 0.5.1

L’MSI scaricato misura **78.385.499 byte**. Lo SHA-256 calcolato con `Get-FileHash` coincide con quello della release.

```text
C27E74E6BDF7BED8647B71C886244C953BC4D32A62EAD699D751AA0461F7A315
```

L’estrazione amministrativa con `msiexec /a` ha restituito il codice **0**.

| Eseguibile estratto (percorso relativo) | Dimensione (byte) |
|---|---:|
| `LocalApp/Programs/MTGtool/mtgtool.exe` | 11.980.931 |
| `LocalApp/Programs/MTGtool/MTGtoolGUI.exe` | 11.031.962 |

L’unico eseguibile avviato è stato `mtgtool.exe --version`, in emulazione x64 su Windows 11 ARM64. `Test-Path` ha confermato la presenza del changelog sotto `_internal`.

```text
> mtgtool.exe --version
mtgtool 0.5.1

> Test-Path _internal/CHANGELOG.md
True
```

La cartella temporanea `mtg-x64-check` è stata rimossa al termine.
