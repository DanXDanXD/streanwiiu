# Wii U Stream Client

App de PC (um executável) para ver o stream do plugin **Screen Streaming** do Wii U.
Abra, digite o IP do console, clique em **Conectar**. O IP fica salvo.

- F11 ou duplo clique no vídeo: tela cheia (Esc sai). `--ip 192.168.0.11` conecta direto.
- Windows: na 1ª vez, permita o app na rede **privada** no firewall (o Wii U envia UDP 9445 para o PC).
- O Menu Home do Wii U não é transmitido (limitação do plugin).

## Como obter o .exe
1. **Local**: instale Python 3.9+ (com tcl/tk) e rode `build_windows.bat` -> `dist\WiiUStreamClient.exe`.
2. **GitHub**: suba esta pasta num repositório e rode a ação *Build Windows exe*; baixe o artefato.

## Protocolo (v1, igual ao plugin atual)
TCP 8092: cliente envia 0x15 a cada ~1s, Wii U responde 0x16.
UDP 9445 (Wii U -> PC), por frame: CRC32 (4B) | tamanho (8B) | JPEG em pedaços de até 1400B. Big-endian.

## Melhorias em relação ao cliente Java
- Ressincronização exata após perda de pacote UDP (perde 1 frame, não 2+).
- Timeout no heartbeat + reconexão automática (o Java trava para sempre se o Wii U parar de responder).
- Limite de sanidade no tamanho do frame; ignora UDP de origens que não sejam o Wii U.
- Mensagens claras (porta ocupada, sem imagem, firewall). Não precisa de Java.

## Testes
`python -m unittest discover -s tests -v` (usa um Wii U simulado em `tests/mock_wiiu.py`).

## Plugin (opcional)
`plugin-heartbeat-timeout.patch` (aplicar em StreamingPluginWiiU): o plugin passa a encerrar
conexões de clientes que sumiram, liberando o slot e parando a codificação. **Não compilado
nem testado em console** (exige o toolchain wut/WUPS; o repositório tem Dockerfile).

Licença: o código do cliente original é GPL-3.0; este app é uma implementação própria do protocolo.
