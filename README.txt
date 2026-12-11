HALL HUB — security camera, voice assistant, music, weather, to-do list, slideshow
==================================================================================

TWO MODES (shown at the bottom-left of the screen)
  🧠 Claude   - internet is up and an API key is set: talk naturally and ask anything,
               e.g. "play something romantic by Arijit", "what's the cricket score",
               "add eggs and bread to the list", "remind me in 20 minutes to check the rice".
  📴 Offline  - no internet: the fixed commands below still work.
  The hub checks the connection every 30 seconds and switches by itself.

ADD YOUR CLAUDE API KEY (once)
  1. Create a key at https://platform.claude.com (Settings -> API keys) and add credit under Billing.
  2. On the laptop:   nano ~/hall-hub/data/anthropic.env
     and make the line read:   ANTHROPIC_API_KEY=sk-ant-...your key...
  3. Restart:   systemctl --user restart hall-hub
  Keep this key private. To use fixed commands only, set USE_CLAUDE = False in config.py.
  To stop web searches (billed per search), set WEB_SEARCH = False in config.py.

HINDI OFFLINE COMMANDS  (say "Alexa", wait for the beep, then speak in Hindi)
  Music     गाना चलाओ                       अरिजीत सिंह के गाने चलाओ
            तुम ही हो चलाओ                  अगला गाना / रोको / फिर से चलाओ / बंद करो
            कौन सा गाना है                  आवाज़ बढ़ाओ / आवाज़ कम करो
  To-do     दूध लिस्ट में जोड़ो             दूध लिस्ट से हटाओ
            लिस्ट में क्या है               लिस्ट साफ़ करो
  Timer     पांच मिनट का टाइमर लगाओ        आधे घंटे का टाइमर लगाओ
  Other     मौसम कैसा है / कल का मौसम        कितने बजे हैं / आज कौन सा दिन है
            चुटकुला सुनाओ                   साउंडबार जोड़ो
  Offline replies are in Hindi when REPLY_LANGUAGE = "hindi".
  Song files keep their English names: Hindi song names are converted to Latin letters to find them.

ENGLISH FIXED COMMANDS  (say "Alexa", wait for the beep, then speak)
  Music     play music                      play songs by Arijit Singh
            play Tum Hi Ho                  next / pause / resume / stop
            what song is this               volume up / volume down
  To-do     add milk to my list             remind me to call the plumber
            remove milk from my list        what's on my list / clear my list
  Weather   what's the weather              what's the weather tomorrow
  Other     what time is it / what's the date
            set a timer for ten minutes     tell me a joke
            connect the soundbar            what can you do

PAIR THE SOUNDBAR (once)
  1. Put the soundbar in Bluetooth pairing mode.
  2. On the laptop, type:   bluetoothctl
     then, one line at a time:
        power on
        agent on
        default-agent
        scan on            (wait until the soundbar's name appears with its address, e.g. AA:BB:CC:DD:EE:FF)
        scan off
        pair AA:BB:CC:DD:EE:FF
        trust AA:BB:CC:DD:EE:FF
        connect AA:BB:CC:DD:EE:FF
        quit
  3. Put the address in config.py:   nano ~/hall-hub/config.py   ->  SOUNDBAR_MAC = "AA:BB:CC:DD:EE:FF"
  4. Restart:   systemctl --user restart hall-hub
  The hub reconnects to the soundbar every minute if it drops.

ADD SONGS AND PHOTOS (from the MacBook, on the same Wi-Fi; replace "you" with your Acer username)
  Songs:   scp -r ~/Music/Hindi you@hallhub.local:Music/
  Photos:  scp -r ~/Pictures/Hall you@hallhub.local:Pictures/
  Songs are found by file name, so names like "Tum Hi Ho - Arijit Singh.mp3" work best.

CAMERA
  Live view:   http://hallhub.local:8081   (user "hall", password in ~/hall-hub/data/camera-password.txt)
  Recordings:  scp -r you@hallhub.local:/var/lib/motion ~/Desktop/hall-recordings
  Clips older than 30 days are deleted automatically.

HINDI VOICE
  REPLY_LANGUAGE = "hindi" in config.py makes Claude reply in Hindi, spoken by the Hindi voice.
  Offline fixed-command replies are still in English. Use "english" to switch back.
  To try another Hindi voice (priyamvada, pratham, or rohan - male, needs Piper 1.5+):
    nano ~/hall-hub/config.py      ->  HINDI_VOICE = "hi_IN-pratham-medium.onnx"
    bash ~/hall-hub/setup.sh       (downloads the new voice; safe to re-run)
    systemctl --user restart hall-hub
  Hear samples first: https://huggingface.co/rhasspy/piper-voices/tree/main/hi/hi_IN

SETTINGS
  City, wake word, slideshow speed, folders:   nano ~/hall-hub/config.py
  then:   systemctl --user restart hall-hub

TROUBLESHOOTING
  See what it hears and any errors:   journalctl --user -u hall-hub -f
  Camera status:                      systemctl status motion
  Doesn't wake up -> speak closer, or check the mic:   wpctl status
  Wakes by mistake -> WAKE_THRESHOLD = 0.7 in config.py
