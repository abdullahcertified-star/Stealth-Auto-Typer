"""Entry point for WriteIt Desktop."""

from src.app import WriteItApp


def main() -> None:
    app = WriteItApp()
    app.mainloop()


if __name__ == "__main__":
    main()
