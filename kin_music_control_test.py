
import kin_music

print("KIN MUSIC CONTROL TEST")

input("Start a song, then press ENTER...")
kin_music.play_pause()

input("Press ENTER to resume...")
kin_music.play_pause()

input("Press ENTER for next track...")
kin_music.next_track()

input("Press ENTER for previous track...")
kin_music.previous_track()

print("MUSIC CONTROL TEST COMPLETE")
