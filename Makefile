PROG := snapshotctl

PREFIX ?= $(HOME)/.local
BINDIR ?= $(PREFIX)/bin
LIBDIR ?= $(PREFIX)/lib/$(PROG)
BASH_COMPLETIONS_DIR ?= $(PREFIX)/share/bash-completion/completions
FISH_COMPLETIONS_DIR ?= $(PREFIX)/share/fish/vendor_completions.d
ZSH_COMPLETIONS_DIR ?= $(PREFIX)/share/zsh/site-functions
MAN1DIR ?= $(PREFIX)/share/man/man1
MAN5DIR ?= $(PREFIX)/share/man/man5
SYSTEMD_USER_DIR ?= $(PREFIX)/share/systemd/user
UNIT := $(PROG)-watch@.service
# The recipes read these paths from the environment, so a path is never part of a command's text
export DESTDIR PREFIX BINDIR LIBDIR BASH_COMPLETIONS_DIR FISH_COMPLETIONS_DIR ZSH_COMPLETIONS_DIR MAN1DIR MAN5DIR SYSTEMD_USER_DIR
# An awk function: S in single quotes, as sh and bash read it back
QUOTED = function quoted(s, n, p, i, o) { n = split(s, p, "\047"); o = p[1]; for (i = 2; i <= n; i++) o = o "\047\\\047\047" p[i]; return "\047" o "\047" }
# An awk function: S as one word of a unit's command line, as it is when plain, else quoted with its quotes, backslashes,
# specifiers and $ escaped
UNIT_WORD = function word(s) { if (s !~ /[^-A-Za-z0-9_.\/@:+=,]/) return s; gsub(/[\\"]/, "\\\\&", s); gsub(/%/, "%%", s); gsub(/\$$/, "$$$$", s); gsub(/\n/, "\\n", s); return "\"" s "\"" }

install: $(PROG)
	install -d "$$DESTDIR$$BINDIR" "$$DESTDIR$$LIBDIR"
	version=$$(./$(PROG) -V | cut -d' ' -f2-) && \
	VERSION=$$version awk '$(QUOTED) /^INSTALLED_MODULE_DIR=/ { $$0 = "INSTALLED_MODULE_DIR=" quoted(ENVIRON["LIBDIR"]) } \
	    /^INSTALLED_VERSION=/ { $$0 = "INSTALLED_VERSION=" quoted(ENVIRON["VERSION"]) } 1' $(PROG) >"$$DESTDIR$$BINDIR/.$(PROG).new"
	chmod 755 "$$DESTDIR$$BINDIR/.$(PROG).new"
	mv -f "$$DESTDIR$$BINDIR/.$(PROG).new" "$$DESTDIR$$BINDIR/$(PROG)"
	install -m644 lib/common.sh libexec/$(PROG)/*.sh "$$DESTDIR$$LIBDIR"
	install -Dm644 completions/bash/$(PROG).bash "$$DESTDIR$$BASH_COMPLETIONS_DIR/$(PROG)"
	install -Dm644 completions/fish/$(PROG).fish "$$DESTDIR$$FISH_COMPLETIONS_DIR/$(PROG).fish"
	install -Dm644 completions/zsh/_$(PROG) "$$DESTDIR$$ZSH_COMPLETIONS_DIR/_$(PROG)"
	install -Dm644 man/$(PROG).1 "$$DESTDIR$$MAN1DIR/$(PROG).1"
	install -Dm644 man/$(PROG).5 "$$DESTDIR$$MAN5DIR/$(PROG).5"
	install -d "$$DESTDIR$$SYSTEMD_USER_DIR"
	awk '$(UNIT_WORD) { out = ""; while ((i = index($$0, "@BINDIR@")) > 0) { rest = substr($$0, i + 8); match(rest, /[ \t]|$$/); \
	    out = out substr($$0, 1, i - 1) word(ENVIRON["BINDIR"] substr(rest, 1, RSTART - 1)); $$0 = substr(rest, RSTART) } print out $$0 }' \
	    systemd/$(UNIT) >"$$DESTDIR$$SYSTEMD_USER_DIR/$(UNIT)"
	chmod 644 "$$DESTDIR$$SYSTEMD_USER_DIR/$(UNIT)"

uninstall:
	rm -f "$$DESTDIR$$BINDIR/$(PROG)"
	rm -rf "$$DESTDIR$$LIBDIR"
	rm -f "$$DESTDIR$$BASH_COMPLETIONS_DIR/$(PROG)"
	rm -f "$$DESTDIR$$FISH_COMPLETIONS_DIR/$(PROG).fish"
	rm -f "$$DESTDIR$$ZSH_COMPLETIONS_DIR/_$(PROG)"
	rm -f "$$DESTDIR$$MAN1DIR/$(PROG).1"
	rm -f "$$DESTDIR$$MAN5DIR/$(PROG).5"
	rm -f "$$DESTDIR$$SYSTEMD_USER_DIR/$(UNIT)"

# Writes the man pages, site/snapshotctl/index.html and the completions from the source and docs/; pandoc renders
# the pages from the RST.
docs:
	python3 scripts/gen-docs.py

test:
	python3 -m pytest tests

.PHONY: install uninstall docs test
