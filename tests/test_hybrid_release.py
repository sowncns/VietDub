import json
import sys
from unittest.mock import patch

import pytest

from scripts import hybrid_release as release


@pytest.mark.parametrize("platform,remote", [("linux","windows"),("win32","linux")])
def test_hybrid_release(platform, remote, tmp_path):
    deb = "VietDub-1.0.2-linux-x64.deb"
    exe = "VietDub-1.0.2-windows-x64-setup.exe"
    local, other = (deb, exe) if platform == "linux" else (exe, deb)
    installer = tmp_path/local
    installer.write_bytes(b"!<arch>\n" if local == deb else b"MZ")
    draft = dict(isDraft=True, targetCommitish="abc", assets=[dict(name=other)], body="notes")
    with patch.object(release, "read") as read, patch.object(release, "run") as run, \
            patch.object(sys, "platform", platform), patch.object(sys, "argv", ["cmd","start","1.0.2"]):
        read.side_effect = ["abc", "", "abc refs/heads/main"]
        release.main()
        assert run.call_args.args[-1] == "cloud_build="+remote
        run.reset_mock()
        sys.argv[1] = "attach"
        sys.argv.append(str(installer))
        read.side_effect = ["abc", "", json.dumps(draft)]
        release.main()
        assert run.call_args_list[0].args == ("gh","release","upload","1.0.2",str(installer))
        for change in [dict(isDraft=False), dict(targetCommitish="other"), dict(assets=[])]:
            run.reset_mock()
            read.side_effect = ["abc", "", json.dumps(dict(draft, **change))]
            with pytest.raises(SystemExit):
                release.main()
            run.assert_not_called()
