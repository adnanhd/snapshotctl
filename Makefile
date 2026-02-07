PREFIX ?= $(HOME)/.local
BINDIR ?= $(PREFIX)/bin
LIBDIR ?= $(PREFIX)/lib/hlinkctl
LIBEXECDIR ?= $(PREFIX)/libexec/hlinkctl
BASH_COMPLETIONS_DIR ?= $(PREFIX)/share/bash-completion/completions
FISH_COMPLETIONS_DIR ?= $(HOME)/.config/fish/completions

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
	@echo "Installation complete."

uninstall:
	@echo "Uninstalling hlinkctl..."
	rm -f $(BINDIR)/hlinkctl
	rm -rf $(LIBDIR)
	rm -rf $(LIBEXECDIR)
	rm -f $(BASH_COMPLETIONS_DIR)/hlinkctl
	rm -f $(FISH_COMPLETIONS_DIR)/hlinkctl.fish
	@echo "Uninstallation complete."

.PHONY: install uninstall
