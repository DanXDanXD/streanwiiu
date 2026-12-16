FROM ghcr.io/wiiu-env/devkitppc:20260225

COPY --from=ghcr.io/wiiu-env/wiiupluginsystem:20260418 /artifacts $DEVKITPRO
COPY --from=ghcr.io/wiiu-env/libmappedmemory:20260331 /artifacts $DEVKITPRO

# libjpeg-turbo oficial do devkitPro (preferido). Se falhar, o build usa as
# bibliotecas pre-compiladas em ./libs (plano B).
RUN (dkp-pacman -Sy --noconfirm ppc-libjpeg-turbo || pacman -Sy --noconfirm ppc-libjpeg-turbo || true)

WORKDIR /project
