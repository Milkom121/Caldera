<p align="center"><img src="desktop/mark.png" width="100" alt="Logo di Caldera"></p>
<h1 align="center">Caldera</h1>
<p align="center">Un’app Windows in italiano per chattare e scrivere codice con i modelli locali di <a href="https://github.com/jesdga95/basalt">Basalt</a>.</p>

## Cosa puoi fare

- **Chat** usa direttamente il modello selezionato. Premi **Carica modello** vicino al selettore per prepararlo prima di scrivere, oppure invia il primo messaggio per avviarlo. Quando è in memoria, lo stesso pulsante permette di liberarla. Per le ricerche web puoi attivare OpenCode.
- **Codice** apre una cartella di progetto e collega al modello locale uno degli agenti installati. La qualità delle chiamate agli strumenti dipende dal modello.
- **I miei modelli** elenca i pacchetti locali, i file mancanti e i download parziali. Puoi caricare un modello, liberare la memoria, sceglierlo per la chat e aprirne la posizione su disco. Disattivare un profilo conserva il file e le sue impostazioni. Dopo aver attivato o disattivato un modello usa **Spegni Caldera**, chiudi la finestra e riapri da Start.
- **Ottimizzazione automatica** si può disattivare per singolo file da **I miei modelli**. La scelta vale dal prossimo caricamento. Se il modello è già in memoria, liberala e ricaricalo. Le preferenze restano in `studio-tuning.json`, separate da `chat.json`.

Al caricamento Caldera legge i metadati del modello e misura RAM, VRAM e carico della CPU. Per Qwen4‑35B, Flash‑Next e Mistral 5 Nano (incluso NemoChonk) affida al motore il dimensionamento della cache degli esperti, regola i margini di memoria e sceglie quando usare la decodifica speculativa. Su Mistral 5 con memoria limitata evita la decodifica speculativa e può ridurre i thread quando la CPU è già impegnata. La libreria mostra i valori comunicati dal motore al caricamento. Le quantità relative agli esperti escludono gli altri pesi e la cache della conversazione.

Le scelte seguono regole locali. Il caricamento non esegue benchmark e conserva il contesto configurato. Per altri modelli con esperti Caldera regola soltanto le riserve assenti. I modelli densi, le configurazioni multi-GPU e i profili con posizionamento manuale degli esperti restano affidati al motore. Se il motore rifiuta i parametri automatici in avvio, Caldera riprova con il profilo originale dopo la chiusura del processo. Per Mistral 5 controlla anche lo spazio per la prima allocazione della cache quando il motore lo indica nel log.
- **Hugging Face** cerca su Hugging Face, anche nei repository della community. Il catalogo stima la compatibilità con RAM, VRAM e spazio su disco. Puoi scaricare i pacchetti compatibili in formato `.basalt`. I file GGUF non sono direttamente utilizzabili.
- **Server** offre un endpoint aggiuntivo con chiave di accesso per le applicazioni esterne. Puoi scegliere indirizzo, porta e modello.
- **Aggiornamenti** confronta le versioni dei componenti esterni con quelle disponibili online. L’installazione degli aggiornamenti resta manuale.

### Configurazione dalla chat

Scrivi la richiesta in **Chat** oppure scegli **Configura Caldera con me** in una nuova conversazione. Puoi chiedere «Quali funzioni ha questo software?», «Quanta memoria ho libera?» o «Imposta il ragionamento breve e scegli Claude Code come agente per Codice».

Per le domande sull’app, la Chat aggiunge alla guida locale una fotografia delle risorse disponibili, dei modelli, degli agenti, della dettatura e del server API. La lettura avviene prima della generazione, quindi la memoria libera può cambiare durante il caricamento. Il riepilogo esclude chiavi API, percorsi locali, nomi dei microfoni e vocabolario personale.

Il modello può proporre la selezione del modello per Chat o Codice, il livello di ragionamento, l’agente, l’apertura di Chat web, l’ottimizzazione di un modello e le preferenze di dettatura (modello, dispositivo, qualità e lingua). La scheda confronta i valori precedenti e quelli proposti. Controllala, poi premi **Applica modifiche** oppure **Annulla**. La conferma vale solo per la proposta corrente. Se un passaggio fallisce, controlla il riepilogo delle modifiche già applicate. Una proposta salvata in cronologia non può essere eseguita riaprendola.

Le proposte richiedono un messaggio di testo senza allegati e un modello in grado di produrre output strutturato. Il riconoscimento delle richieste è ottimizzato per l’italiano. Nella chat normale i modelli restano locali. Per la ricerca web si apre una sessione separata di OpenCode con autorizzazioni per ogni ricerca o lettura di pagina. Server, chiavi, comandi di sistema, download e aggiornamenti si gestiscono dai rispettivi pannelli.

### Dettatura con Whisper4Windows

Selezionando un modello in **Impostazioni → Dettatura**, Caldera chiede subito al servizio condiviso di rilasciare quello precedente e caricare la nuova scelta. Salva il modello in Caldera dopo la conferma del servizio. **Salva** applica anche le altre preferenze. La voce **In memoria** segue il modello effettivamente attivo, che può cambiare anche da Whisper4Windows. Il predefinito dell’app Windows è indipendente.

Se il servizio Whisper4Windows supporta Cohere Transcribe 2 e trova il file locale verificato `models/cohere/cohere-transcribe-2.0-Q4_K_M.gguf`, **Impostazioni → Dettatura** permette di selezionarlo. Il modello lavora su CPU, con punteggiatura integrata e trascrizione letterale. Il catalogo degli aggiornamenti automatici delle revisioni riguarda solo i modelli Whisper.

Il microfono accanto a Invio funziona in Chat e Codice. Attendi **In ascolto**, detta e scegli **Termina e trascrivi** oppure premi Invio. Esc annulla. La trascrizione viene inserita nella bozza nel punto in cui si trova il cursore. Puoi correggerla prima di inviarla.

In **Impostazioni → Dettatura** scegli il modello, la lingua, la qualità e il microfono. Il vocabolario suggerisce parole al modello e sostituisce le istruzioni per la punteggiatura avanzata. La modalità automatica considera la VRAM disponibile e il modello già in memoria. Le preferenze di Caldera si salvano separatamente. Per dettare in inglese usa il rilevamento automatico. Per tradurre in inglese scegli un modello diverso da Turbo.

In **Aggiornamenti → Modelli di dettatura** puoi scaricare o aggiornare sette modelli multilingue di faster-whisper. Caldera controlla ogni giorno le revisioni su Hugging Face e permette un controllo manuale. Scarica i file solo dopo conferma e ne verifica dimensioni e hash prima di attivare la nuova revisione nella cache condivisa con Whisper4Windows. Quella precedente resta sul disco. Un modello già caricato usa la nuova revisione al successivo caricamento. Il controllo invia a Hugging Face gli identificativi dei sette repository, senza audio o trascrizioni.

Serve Whisper4Windows con il servizio locale su 127.0.0.1, porta 8000. Caldera può avviare il backend installato nella cartella utente standard. Il servizio è condiviso con Whisper4Windows e gestisce una registrazione alla volta. Il limite per ciascuna dettatura in Caldera è di dieci minuti. Whisper4Windows può scrivere estratti del testo nei propri log locali.

### Ragionamento in Chat

**Automatico** sceglie per ogni messaggio uno dei livelli dichiarati dal modello. Usa regole locali basate sul testo, sulla presenza di allegati e sul turno precedente. Il livello scelto compare sotto la risposta. Puoi sostituirlo con una scelta manuale. Le conversazioni già salvate conservano la loro impostazione.

## Prima installazione su Windows x64

Servono una GPU NVIDIA Blackwell compatibile con Basalt 0.10.0 (SM 120), driver compatibili, CUDA 13 e cuBLAS nel `PATH`. Consulta i [requisiti del motore](https://github.com/jesdga95/basalt/blob/v0.10.0/docs/platforms.md). Prepara anche Python 3.12 x64 con `py.exe` e pip, .NET Framework 4.8, [WebView2 Runtime](https://developer.microsoft.com/microsoft-edge/webview2/) e un primo [modello in formato Basalt](https://github.com/jesdga95/basalt/tree/v0.10.0/docs/models).

Apri PowerShell e sostituisci il percorso di esempio con quello del tuo modello.

~~~powershell
git clone https://github.com/Milkom121/Caldera.git
Set-Location Caldera
powershell.exe -NoProfile -ExecutionPolicy Bypass -File .\Install.ps1 -ModelPath "D:\Modelli\esempio.basalt"
~~~

Lo script scarica Basalt 0.10.0 e il pacchetto WebView2 1.0.4402.50, controlla i due archivi con SHA-256, installa le dipendenze Python e compila la finestra desktop. Crea i collegamenti in Start e sul desktop. Il primo modello compare come `locale` e rimane nel percorso originale.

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
