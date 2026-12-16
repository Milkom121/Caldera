<p align="center"><img src="desktop/mark.png" width="100" alt="Logo di Caldera"></p>
<h1 align="center">Caldera</h1>
<p align="center">Un’app Windows in italiano per chattare e scrivere codice con i modelli locali di <a href="https://github.com/jesdga95/basalt">Basalt</a>.</p>

## Cosa puoi fare

- **Chat** usa direttamente il modello selezionato. Per le ricerche web puoi attivare OpenCode.
- **Codice** apre una cartella di progetto e collega al modello locale uno degli agenti installati. La qualità delle chiamate agli strumenti dipende dal modello.
- **Modelli** cerca su Hugging Face, anche nei repository della community. Il catalogo stima la compatibilità con RAM, VRAM e spazio su disco. Puoi scaricare i pacchetti compatibili in formato `.basalt`. I file GGUF non sono direttamente utilizzabili.
- **Server** offre un endpoint aggiuntivo con chiave di accesso per le applicazioni esterne. Puoi scegliere indirizzo, porta e modello.
- **Aggiornamenti** confronta le versioni dei componenti esterni con quelle disponibili online. L’installazione degli aggiornamenti resta manuale.

## Prima installazione su Windows x64

Servono una GPU NVIDIA Blackwell compatibile con Basalt 0.7.3 (SM 120), driver compatibili, CUDA 13 e cuBLAS nel `PATH`. Consulta i [requisiti del motore](https://github.com/jesdga95/basalt/blob/v0.7.3/docs/platforms.md). Prepara anche Python 3.12 x64 con `py.exe` e pip, .NET Framework 4.8, [WebView2 Runtime](https://developer.microsoft.com/microsoft-edge/webview2/) e un primo [modello in formato Basalt](https://github.com/jesdga95/basalt/tree/v0.7.3/docs/models).

Apri PowerShell e sostituisci il percorso di esempio con quello del tuo modello.

~~~powershell
git clone https://github.com/Milkom121/Caldera.git
Set-Location Caldera
powershell.exe -NoProfile -ExecutionPolicy Bypass -File .\Install.ps1 -ModelPath "D:\Modelli\esempio.basalt"
~~~

Lo script scarica Basalt 0.7.3 e il pacchetto WebView2 1.0.4402.50, controlla i due archivi con SHA-256, installa le dipendenze Python e compila la finestra desktop. Crea i collegamenti in Start e sul desktop. Il primo modello compare come `locale` e rimane nel percorso originale.

| Cartella | Contenuto |
| --- | --- |
| `Documenti\Basalt` | Motore, ambiente Python, interfaccia e configurazione `chat.json` |
| `%LOCALAPPDATA%\Programs\Caldera` | Eseguibile Windows e librerie WebView2 |
| `%LOCALAPPDATA%\Basalt` | Profilo WebView2, cronologia locale e profili degli agenti |

**Hai già Basalt o Caldera?** Lo script si ferma se trova una delle due cartelle di installazione. Per verificare la compilazione senza modificare l’installazione esistente, aggiungi `-StagingRoot "D:\TestCaldera"`. Questa modalità non crea collegamenti. L’eseguibile continua a cercare il motore in Documenti.

Apri **Caldera** da Start. La finestra comunica con `127.0.0.1:8088` e carica il modello alla prima richiesta. Se la finestra non si apre, verifica la porta e consulta `avvio.log` nella cartella del motore.

## Agenti facoltativi

Per la chat locale di base non occorrono agenti. Per la modalità Codice installa i componenti che ti interessano e scegli l’agente nelle impostazioni. Gli adattatori sono sperimentali e dipendono dalle versioni e dai percorsi dei programmi esterni.

Per **OpenCode** e **Codex CLI** usa Node.js x64 e npm con il prefisso utente predefinito `%APPDATA%\npm`. Puoi eseguire le due righe separatamente.

~~~powershell
npm.cmd install -g opencode-ai@1.19.6
npm.cmd install -g @openai/codex@0.177.1
~~~

Per **Pi** e **Qwen Code**, dalla cartella del repository con Node.js in `%ProgramFiles%\nodejs`, esegui questi comandi dopo l’installazione di Caldera.

~~~powershell
$dest = "$env:LOCALAPPDATA\Programs\Caldera\agents-v1"
New-Item -ItemType Directory -Path $dest -Force | Out-Null
Copy-Item .\agents\package*.json -Destination $dest
npm.cmd ci --prefix $dest --ignore-scripts --no-audit --no-fund
~~~

Per **DeepSeek Harness** installa l’SDK nella cartella dedicata.

~~~powershell
py.exe -3.12 -m pip install --only-binary=:all: --target "$env:LOCALAPPDATA\Programs\Caldera\dsh-0.3.0rc2" deepseek-harness-sdk==0.3.0rc2
~~~

L’adattatore **Claude Code** cerca `%USERPROFILE%\.local\bin\claude.exe`. Segui le [istruzioni del produttore](https://code.claude.com/docs/en/setup) e verifica le condizioni di utilizzo del client. Caldera non include eseguibili, abbonamenti o credenziali degli agenti.

## Dati e rete

La cronologia e gli allegati restano nel profilo locale dell’app. Le ricerche web con OpenCode possono inviare le query a Exa e contattare i siti richiesti. Catalogo e controlli di versione richiedono connessioni esterne. Apri solo progetti affidabili e controlla le richieste di accesso ai file, di modifica e di esecuzione dei comandi.

Il server aggiuntivo è facoltativo. Preferisci `127.0.0.1` se il client è sullo stesso PC. In LAN il traffico HTTP, compresa la chiave, viaggia in chiaro. Usa solo reti private affidabili ed evita di esporre la porta a Internet.

## Sorgenti e componenti esterni

`app/` contiene l’interfaccia e gli adattatori Python, `desktop/` il client WinForms e le risorse grafiche, `agents/` le versioni npm bloccate per Pi e Qwen Code.

Basalt è sviluppato da Jesús Gulfo e distribuito con [licenza MIT](licenses/Basalt-MIT.txt). WebView2, gli agenti e i modelli mantengono le rispettive licenze. Per il codice specifico di Caldera non è stata scelta una licenza di distribuzione separata.
