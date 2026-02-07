PREFIX ?= $(HOME)/.local
BINDIR ?= $(PREFIX)/bin
LIBDIR ?= $(PREFIX)/lib/snapctl
LIBEXECDIR ?= $(PREFIX)/libexec/snapctl
BASH_COMPLETIONS_DIR ?= $(PREFIX)/share/bash-completion/completions
FISH_COMPLETIONS_DIR ?= $(HOME)/.config/fish/completions

install: snapctl
	@echo "Installing snapctl..."
	install -d $(BINDIR)
	install -m 755 snapctl $(BINDIR)
	@echo "Installing libraries..."
	install -d $(LIBDIR)
	install -m 644 lib/*.sh $(LIBDIR)
	@echo "Installing command modules..."
	install -d $(LIBEXECDIR)
	install -m 644 libexec/snapctl/*.sh $(LIBEXECDIR)
	@echo "Installing Bash completions..."
	install -d $(BASH_COMPLETIONS_DIR)
	install -m 644 completions/bash/snapctl.bash $(BASH_COMPLETIONS_DIR)/snapctl
	@echo "Installing Fish completions..."
	install -d $(FISH_COMPLETIONS_DIR)
	install -m 644 completions/fish/snapctl.fish $(FISH_COMPLETIONS_DIR)/snapctl.fish
	@echo "Installation complete."

uninstall:
	@echo "Uninstalling snapctl..."
	rm -f $(BINDIR)/snapctl
	rm -rf $(LIBDIR)
	rm -rf $(LIBEXECDIR)
	rm -f $(BASH_COMPLETIONS_DIR)/snapctl
	rm -f $(FISH_COMPLETIONS_DIR)/snapctl.fish
	@echo "Uninstallation complete."

.PHONY: install uninstall
