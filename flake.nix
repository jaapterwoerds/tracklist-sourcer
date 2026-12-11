{
  description = "tracklist-sourcer: turn a YouTube DJ set into a filled Bandcamp cart";

  inputs = {
    nixpkgs.url = "github:NixOS/nixpkgs/nixos-unstable";
    flake-utils.url = "github:numtide/flake-utils";
  };

  outputs = { self, nixpkgs, flake-utils }:
    flake-utils.lib.eachDefaultSystem (system:
      let
        pkgs = import nixpkgs { inherit system; };
        lib = pkgs.lib;
        python = pkgs.python3;

        runtimeDeps = ps: with ps; [ yt-dlp httpx rich playwright ];
        devDeps = ps: with ps; [ pytest ];

        # Playwright browsers: nixpkgs ships patched browsers on Linux only.
        # On macOS we drive the locally installed Google Chrome instead.
        browserEnv =
          if pkgs.stdenv.isLinux then {
            PLAYWRIGHT_BROWSERS_PATH = "${pkgs.playwright-driver.browsers}";
            PLAYWRIGHT_SKIP_VALIDATE_HOST_REQUIREMENTS = "true";
          } else {
            TRACKLIST_SOURCER_BROWSER_CHANNEL = "chrome";
          };

        app = python.pkgs.buildPythonApplication {
          pname = "tracklist-sourcer";
          version = "0.1.0";
          pyproject = true;
          src = ./.;
          build-system = [ python.pkgs.hatchling ];
          dependencies = runtimeDeps python.pkgs;
          nativeCheckInputs = [ python.pkgs.pytestCheckHook ];
          makeWrapperArgs = lib.concatLists
            (lib.mapAttrsToList (name: value: [ "--set-default" name value ]) browserEnv);
        };
      in
      {
        packages.default = app;

        # `nix flake check` builds the package, which runs the pytest suite.
        checks.default = app;

        apps.default = {
          type = "app";
          program = "${app}/bin/tracklist-sourcer";
        };

        devShells.default = pkgs.mkShell ({
          packages = [
            (python.withPackages (ps: runtimeDeps ps ++ devDeps ps))
            pkgs.ruff
          ];
          shellHook = ''
            export PYTHONPATH="$PWD/src''${PYTHONPATH:+:$PYTHONPATH}"
            echo "tracklist-sourcer dev shell — run: python -m tracklist_sourcer <youtube-url>"
          '';
        } // browserEnv);
      });
}
