"""VS Code の拡張機能（integrations\\vscode）を .vsix にまとめる。標準ライブラリだけ（Node も vsce も要らない）。

使い方：py tools\\make_vsix.py
  → integrations\\vscode\\yomipop.vsix ができる。入れるには code --install-extension integrations\\vscode\\yomipop.vsix
"""

from __future__ import annotations

import json
import os
import sys
import zipfile
from xml.sax.saxutils import escape, quoteattr

SOURCE = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "integrations", "vscode")
FILES = ["package.json", "extension.js", "icon.png"]

CONTENT_TYPES = """<?xml version="1.0" encoding="utf-8"?>
<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">
  <Default Extension=".json" ContentType="application/json"/>
  <Default Extension=".js" ContentType="application/javascript"/>
  <Default Extension=".png" ContentType="image/png"/>
  <Default Extension=".vsixmanifest" ContentType="text/xml"/>
</Types>
"""


def vsix_manifest(package: dict) -> str:
    kind = ",".join(package.get("extensionKind", []))
    return f"""<?xml version="1.0" encoding="utf-8"?>
<PackageManifest Version="2.0.0" xmlns="http://schemas.microsoft.com/developer/vsx-schema/2011" xmlns:d="http://schemas.microsoft.com/developer/vsx-schema-design/2011">
  <Metadata>
    <Identity Language="en-US" Id={quoteattr(package["name"])} Version={quoteattr(package["version"])} Publisher={quoteattr(package["publisher"])}/>
    <DisplayName>{escape(package["displayName"])}</DisplayName>
    <Description xml:space="preserve">{escape(package["description"])}</Description>
    <Categories>{escape(",".join(package.get("categories", [])))}</Categories>
    <GalleryFlags>Public</GalleryFlags>
    <Properties>
      <Property Id="Microsoft.VisualStudio.Code.Engine" Value={quoteattr(package["engines"]["vscode"])}/>
      <Property Id="Microsoft.VisualStudio.Code.ExtensionKind" Value={quoteattr(kind)}/>
    </Properties>
    <Icon>extension/{escape(package["icon"])}</Icon>
  </Metadata>
  <Installation>
    <InstallationTarget Id="Microsoft.VisualStudio.Code"/>
  </Installation>
  <Dependencies/>
  <Assets>
    <Asset Type="Microsoft.VisualStudio.Code.Manifest" Path="extension/package.json" Addressable="true"/>
    <Asset Type="Microsoft.VisualStudio.Services.Icons.Default" Path="extension/{escape(package["icon"])}" Addressable="true"/>
  </Assets>
</PackageManifest>
"""


def main() -> int:
    with open(os.path.join(SOURCE, "package.json"), encoding="utf-8") as f:
        package = json.load(f)
    out = os.path.join(SOURCE, f"{package['name']}.vsix")
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("extension.vsixmanifest", vsix_manifest(package))
        z.writestr("[Content_Types].xml", CONTENT_TYPES)
        for name in FILES:
            z.write(os.path.join(SOURCE, name), f"extension/{name}")
    print(out)
    return 0


if __name__ == "__main__":
    sys.exit(main())
