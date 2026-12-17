"""Install the host release in a temporary prefix and exercise fire as a user."""
import json
import os
from pathlib import Path
import subprocess as sp
import sys
import tempfile


def smoke(dist, work):
    version = (dist / 'VERSION').read_text().strip()
    prefix = work / 'Fire kit'
    windows = os.name == 'nt'
    if windows:
        install = ['powershell.exe', '-NoProfile', '-ExecutionPolicy', 'Bypass', '-File',
                   dist / 'install.ps1', '-Prefix', prefix]
    else:
        install = ['/bin/sh', dist / 'install.sh', '--prefix', prefix]
    sp.run(install, cwd=work, check=True, timeout=90)
    fire = prefix / 'bin' / ('fire.cmd' if windows else 'fire')

    def run(*args, status=0):
        p = sp.run([fire, *args], cwd=work, capture_output=True, text=True, timeout=180)
        if p.returncode != status:
            raise AssertionError((args, p.returncode, p.stdout, p.stderr))
        return p.stdout.strip()

    assert run('--version') == 'fire ' + version
    assert 'usage: fire ' in run()
    assert 'lint' in run('help', 'lint')
    assert json.loads(run('doctor', '--json'))['ok']
    assert 'F001' in run('rules', 'F001')
    assert len(json.loads(run('rules', '--json'))) == 10
    (work / 'low.zig').write_text('pub fn low(x: u64) u64 { return @min(x, 50); }\n')
    (work / 'high.rs').write_text('pub fn high(x: u64) -> u64 { x.saturating_add(1) }\n')
    module = run('transpile', 'low.zig', 'high.rs')
    assert module == run('port', '--native-check', 'low.zig', 'high.rs')
    (work / 'ported.fire').write_text(module + '\n#eval high(low(41))\n')
    assert run('run', 'ported.fire') == 'high(low(41)) = 42'
    run('ainit', 'hello')
    project = work / 'hello'
    assert 'fire lint' in (project / 'AGENTS.md').read_text()
    run('-C', 'hello', 'fmt', '--check')
    assert json.loads(run('-C', 'hello', 'lint', '--strict', '--json')) == []
    for action in ['check', 'test']:
        assert json.loads(run('-C', 'hello', action, '--json'))['ok']
    assert run('-C', 'hello', 'run') == 'main() = 42'
    run('-C', 'hello', 'build', '--release')
    binary = project / 'target/release' / ('hello.exe' if windows else 'hello')
    assert sp.check_output([binary], text=True, timeout=10).strip() == 'main() = 42'
    warning = project / 'tests/warning.fire'
    warning.write_text('def keep(x: u64) : u64 := main()\n')
    item, = json.loads(run('-C', 'hello', 'lint', '--json', '--strict', status=1))
    assert (item['code'], item['line'], Path(item['path'])) == ('F001', 1, Path('tests/warning.fire'))
    print('Installed fire', version, 'CLI, project, proof, lint and release binary passed')


if __name__ == '__main__':
    with tempfile.TemporaryDirectory() as tmp:
        smoke(Path(sys.argv[1]).resolve(), Path(tmp))
