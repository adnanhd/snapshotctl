PREFIX ?= $(HOME)/.local
BINDIR ?= $(PREFIX)/bin
LIBDIR ?= $(PREFIX)/lib/hlinkctl
LIBEXECDIR ?= $(PREFIX)/libexec/hlinkctl
BASH_COMPLETIONS_DIR ?= $(PREFIX)/share/bash-completion/completions
FISH_COMPLETIONS_DIR ?= $(HOME)/.config/fish/completions
ZSH_COMPLETIONS_DIR ?= $(PREFIX)/share/zsh/site-functions
MAN1DIR ?= $(PREFIX)/share/man/man1
MAN5DIR ?= $(PREFIX)/share/man/man5

install: hlinkctl
	@echo "Installing hlinkctl..."
	install -d $(BINDIR)
	install -m 755 hlinkctl $(BINDIR)
	@echo "Installing libraries..."
	install -d $(LIBDIR)
	install -m 644 lib/*.sh $(LIBDIR)
	@echo "Installing command modules..."
	install -d $(LIBEXECDIR)
	install -m 644 libexec/hlinkctl/*.sh $(LIBEXECDIR)
	@echo "Installing Bash completions..."
	install -d $(BASH_COMPLETIONS_DIR)
	install -m 644 completions/bash/hlinkctl.bash $(BASH_COMPLETIONS_DIR)/hlinkctl
	@echo "Installing Fish completions..."
	install -d $(FISH_COMPLETIONS_DIR)
	install -m 644 completions/fish/hlinkctl.fish $(FISH_COMPLETIONS_DIR)/hlinkctl.fish
	@echo "Installing Zsh completions..."
	install -d $(ZSH_COMPLETIONS_DIR)
	install -m 644 completions/zsh/_hlinkctl $(ZSH_COMPLETIONS_DIR)/_hlinkctl
	@echo "Installing manual pages..."
	install -d $(MAN1DIR) $(MAN5DIR)
	install -m 644 man/hlinkctl.1 $(MAN1DIR)
	install -m 644 man/hlinkctl.myrsyncbackup.5 $(MAN5DIR)
	@echo "Installation complete."

uninstall:
	@echo "Uninstalling hlinkctl..."
	rm -f $(BINDIR)/hlinkctl
	rm -rf $(LIBDIR)
	rm -rf $(LIBEXECDIR)
	rm -f $(BASH_COMPLETIONS_DIR)/hlinkctl
	rm -f $(FISH_COMPLETIONS_DIR)/hlinkctl.fish
	rm -f $(ZSH_COMPLETIONS_DIR)/_hlinkctl
	rm -f $(MAN1DIR)/hlinkctl.1
	rm -f $(MAN5DIR)/hlinkctl.myrsyncbackup.5
	@echo "Uninstallation complete."

test:
	tests/test.sh

.PHONY: install uninstall test
