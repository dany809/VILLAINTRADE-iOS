; Keep runtime data separate from program files. Never remove user databases,
; Research30 journals, protected keys, backups or settings during upgrade/remove.
!macro customInstall
  DetailPrint "VILLAINTRADE keeps account and research data outside the application directory."
!macroend
!macro customUnInstall
  DetailPrint "VILLAINTRADE account data, study journals and backups have been preserved."
!macroend
