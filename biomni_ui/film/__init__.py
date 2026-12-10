"""Research short films: a session made into a narrated film that plays by itself, in the background.

The film is made by the open-source research-film package (third_party/aipoch/package), run by Node. Two kinds, with different logic:

- "explain": the model writes a screenplay from the session (the question, the method, the results, the catch, the conclusion) and the animations of its scenes.
- "replay": the film REPLAYS the session in a re-creation of the application's window. The session is frozen into ordered evidence (the request, each operation with its code and its
  output, the answer, the files); the model only chooses which records to show, in order, and writes the narration for each; the picture is the record itself.

Two film makers run that package: "standard" (as it is: its own look, English) and "adapted" (this app's window, name and colours; English or Chinese). Everything they need besides the
app (the package's libraries and the narration voice) is the film component, downloaded on request (component.py). jobs.py runs a film in the background in five steps (read the session,
write the script, speak it, build the player, put it together); aipoch.py runs the package; the result is one HTML file (player.html) with its voice inside, and its source archive.

replay_file.py is the other, much smaller thing: the step-by-step replay of a session as one HTML file with a small player of its own (no film component, no model, no voice).
"""
