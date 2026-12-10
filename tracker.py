"""Use M01's preserved algorithm, or opt into historical archive counts."""
import sys
import archive_replay
import m01
if __name__=="__main__":
    if len(sys.argv)>1 and sys.argv[1]=="archive":
        del sys.argv[1]
        archive_replay.main()
    else:
        m01.main()
