"""Publish the generated Kodi repository to PECASCUCO/pecascuco.github.io."""
import subprocess
from pathlib import Path
from shutil import copytree
from tempfile import TemporaryDirectory

ROOT = Path(__file__).resolve().parent
REMOTE = "https://github.com/PECASCUCO/pecascuco.github.io.git"
DIRECTORY = "torrent-directo"


def publish():
    source = ROOT / DIRECTORY
    if not (source / "comun" / "addons.xml.sha256").is_file():
        raise SystemExit("Primero genera y verifica el repositorio local.")
    with TemporaryDirectory(prefix="torrentdirecto-publicacion-") as temp:
        destination = Path(temp) / "builds"
        subprocess.run(["git", "clone", "--depth", "1", "--no-checkout", "--branch", "main",
                        REMOTE, str(destination)], check=True)

        def git(*args, **kwargs):
            return subprocess.run(["git", "-C", str(destination), *args], check=True, **kwargs)

        git("read-tree", "HEAD")
        copytree(source, destination / DIRECTORY)
        git("add", "--", DIRECTORY)
        staged = git("diff", "--cached", "--name-only", text=True, capture_output=True).stdout.splitlines()
        if not staged:
            print("GitHub ya tiene los archivos publicados.")
            return
        if not all(name.startswith(DIRECTORY + "/") for name in staged):
            raise SystemExit("Hay cambios fuera de la carpeta de Torrent Directo.")
        git("-c", "user.name=PECASCUCO", "-c", "user.email=PECASCUCO@users.noreply.github.com",
            "commit", "-m", "Actualizar repositorio de Kodi para Torrent Directo")
        git("push", "origin", "HEAD:main")


if __name__ == "__main__":
    publish()
