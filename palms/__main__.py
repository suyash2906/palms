import sys

# The tracker runs as a second process, which loads this file again under
# another name. Only the first one may start the app.
if __name__ == "__main__":
    from palms.app import main

    sys.exit(main())
