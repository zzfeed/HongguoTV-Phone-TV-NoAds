import argparse
import os
import subprocess
import sys
from pathlib import Path

from app_build import add_variant_argument
from mirrors import china_mirror_environment, mirrored_pub_lockfile

root = Path(__file__).resolve().parents[1]
parser = argparse.ArgumentParser()
parser.add_argument('--abi', action='append', choices=['arm64-v8a', 'armeabi-v7a', 'x86_64'])
parser.add_argument('--cn-mirrors', action='store_true', help='使用国内镜像源构建')
add_variant_argument(parser)
parser.add_argument('--debug', action='store_true', help='构建Debug版本APK，不使用release签名')
options = parser.parse_args()

abis = options.abi or ['arm64-v8a']
target_platforms = {
    'arm64-v8a': 'android-arm64',
    'armeabi-v7a': 'android-arm',
    'x86_64': 'android-x64',
}

with china_mirror_environment(os.environ, options.cn_mirrors) as env:
    # 1. 构建原生Go库（debug/release都需要）
    subprocess.run(
        [sys.executable, str(Path(__file__).parent / 'build_native.py'),
         '--platform', 'android', *[f'--abi={abi}' for abi in abis]],
        cwd=root, env=env, check=True
    )

    # 2. 获取Flutter依赖
    with mirrored_pub_lockfile(root, env):
        subprocess.run(['flutter', 'pub', 'get'], cwd=root, env=env, check=True)

    # 3. 构建APK，根据参数选择模式
    build_mode = '--debug' if options.debug else '--release'
    flutter_cmd = [
        'flutter', 'build', 'apk', build_mode,
        '--split-per-abi', '--no-pub',
        *[f'--target-platform={target_platforms[abi]}' for abi in abis]
    ]
    subprocess.run(flutter_cmd, cwd=root, env=env, check=True)

    # 4. 收集产物
    dist_dir = root / 'dist' / 'android'
    dist_dir.mkdir(parents=True, exist_ok=True)

    if options.debug:
        # Debug模式：直接收集debug APK到dist目录
        import shutil
        for abi in abis:
            apk_source = root / 'build' / 'app' / 'outputs' / 'flutter-apk' / f'app-{abi}-debug.apk'
            if not apk_source.is_file():
                raise SystemExit(f'缺少Debug APK：{apk_source}')
            # debug包命名和release保持一致格式，方便artifact上传
            from app_build import BuildVariant
            variant = BuildVariant(options.all_sources)
            import re
            match = re.search(r'^version:\s*([\w.+-]+)\s*$',
                              (root / 'pubspec.yaml').read_text(encoding='utf-8'), re.MULTILINE)
            if not match:
                raise SystemExit('pubspec.yaml 缺少合法版本号。')
            version = match.group(1).split('+')[0]
            artifact_name = f'HongguoTV-{version}-{abi}-debug.apk'
            shutil.copy2(apk_source, dist_dir / artifact_name)
            print(dist_dir / artifact_name)
    else:
        # Release模式：走原有打包流程，校验原生库完整性
        subprocess.run(
            [sys.executable, str(Path(__file__).parent / 'package_release.py'),
             '--platform', 'android', *[f'--abi={abi}' for abi in abis]],
            cwd=root, env=env, check=True
        )
