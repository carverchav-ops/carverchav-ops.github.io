"""PyInstaller entry point."""
import multiprocessing

from appln.app import main

if __name__ == "__main__":
    multiprocessing.freeze_support()
    main()
