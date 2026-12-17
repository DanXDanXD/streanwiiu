# Screen Streaming (port para Aroma)

Port do plugin **Screen Streaming / Gamepad streaming tool** (Maschell, GPL-3.0) do WUPS 0.1 / Tiramisu
para **WUPS 0.9 / Aroma**. Transmite a tela do Gamepad (ou da TV) em JPEG por UDP para o
**Wii U Stream Client** no PC. O protocolo é o mesmo da versão original, então o app de PC
funciona sem mudanças.

> **Status:** o código foi verificado contra os headers reais do wut/WUPS e a parte de rede foi
> testada (PowerPC big-endian no emulador + app de PC). **Ainda não foi compilado em .wps nem
> testado num Wii U de verdade.** Veja "Se der erro" abaixo.

## 1. Gerar o .wps (GitHub, sem instalar nada)
1. Crie um repositório no GitHub (pode ser privado) e envie **todo o conteúdo desta pasta**
   (inclusive a pasta oculta `.github`). Se ela não subir, vá em *Actions → New workflow →
   set up a workflow yourself* e cole o conteúdo de `.github/workflows/build.yml`.
2. Aba **Actions → Build plugin (.wps) → Run workflow**.
3. Quando terminar, baixe o artefato **screenstreaming-wps** (contém `screenstreaming.wps`).
   Se falhar, baixe o artefato **build-log** e me envie o texto.

## 2. Instalar no Wii U
Copie `screenstreaming.wps` para `sd:/wiiu/environments/aroma/plugins/` e reinicie o Aroma.
Remova o antigo `screenstreaming.mod` (não funciona no Aroma). Para desinstalar, apague o `.wps`.

## 3. Usar
- Menu de configuração do Aroma (L + D-Pad ↓ + Minus) → **Screen Streaming**:
  ligar/desligar, tela (Gamepad ou TV) e resolução (240p/360p/480p). As escolhas ficam salvas.
- No PC, abra o **Wii U Stream Client**, digite o IP do Wii U e clique em Conectar.
- O plugin escuta TCP **8092** (heartbeat) e envia vídeo UDP para a porta **9445** do PC.
  Libere o UDP 9445 no firewall do Windows (rede privada).
- O vídeo só é enviado com o app em primeiro plano (o menu HOME não é transmitido).

## Novidades da v0.5 (conexão estável em jogos)
- **Corrige a conexão caindo em jogos:** a thread de rede agora tem prioridade 16 (igual à dos jogos);
  antes era 31 (a mais baixa) e não recebia CPU em jogos pesados. Timeout do heartbeat: 20 s.
- Nova opção **Encoder priority**: Game first / Balanced (padrão) / Stream first. Vale na próxima
  abertura de app. "Stream first" dá mais FPS, mas pode deixar o jogo mais lento.

## Novidades da v0.4 (diagnóstico + jogos)
- **Screen to stream: Auto.** Transmite o Gamepad e, se o jogo não desenhar nele, usa a TV.
  (Muitos jogos só desenham na TV: com "Gamepad" selecionado, ficava sem imagem.)
- Não depende mais do estado "primeiro plano" (pouco confiável em jogos).
- **Diagnóstico remoto:** o app de PC (v1.1+) pede contadores ao plugin (byte 0x17 -> 0x18 + 40 bytes)
  e mostra na tela o que está acontecendo, com dicas em português. Clientes antigos continuam funcionando.

## Novidades da v0.3 (mais FPS)
- **Não captura o frame quando todos os encoders estão ocupados** (antes copiava pela GPU e descartava).
- **JPEG com DCT rápida** (`TJFLAG_FASTDCT`): codifica mais rápido com perda mínima de qualidade.
- **Opção "Encoder threads" (1 ou 2)** no menu. Padrão: 2. Vale a partir da próxima abertura de
  jogo/app. Se o jogo ficar mais lento ou instável, volte para 1.
- Dica: 240p é a resolução mais rápida; 480p limita em ~10 FPS no processador do Wii U.

## O que mudou em relação ao original
- API nova do WUPS (config/storage/hooks) e sem `libutils`: servidor TCP e threads próprios.
- Imagens do GX2 alocadas com **mapped memory** (necessário no Aroma; igual ao SwipSwapMe).
- Encerra a conexão de clientes que sumiram (6 s sem heartbeat), liberando o slot.
- Sem condição de corrida ao trocar de cliente (o envio é protegido por mutex).
- Para e libera tudo ao fechar o app; reconecta sozinho ao abrir outro (o app de PC reconecta).

## Se der erro
- **Erro de compilação:** envie o `build.log`. Os pontos mais prováveis são a assinatura de alguma
  função do WUPS/wut ou o link com o libjpeg-turbo (o Dockerfile tenta o pacote `ppc-libjpeg-turbo`
  do devkitPro e, se não houver, usa as bibliotecas antigas de `libs/`).
- **Aroma reclama de módulo ausente:** o plugin usa o módulo *MappedMemory* (o mesmo do SwipSwapMe).
- **Jogo trava ao conectar:** apague o `.wps` e me conte em qual jogo/resolução. Compile com
  `make DEBUG=1` para logs (OSReport).

Licença: GPL-3.0 (obra derivada de Maschell/StreamingPluginWiiU; `CThread.h` de Dimok/wiiload).
