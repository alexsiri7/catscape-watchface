// NEW ART, not drawn by the game. Catscape has only standing/run/jump sprites for Lyra, so these
// three poses were drawn for the watch face in the game's exact format: 16x9 strings for the game's
// drawSprite(), the game's CAT_PAL letters (o orange, d dark stripe, w white, k eye/dark, p nose),
// bottom row = feet line, facing right. Each reuses her real head (CAT_TOP rows 0-3, cols 11-14:
// "o..o" / "oooo" / "okok" / "oopo"), her back stripes and her white chin/paws.
// game_page.mjs's __lyra draws them with the game's own drawSprite, exactly like the game's sprites.
export const LYRA_POSES = {
  // Loaf: legs tucked, head resting low on the body, tail wrapped along the bottom.
  loaf: [
    "................",
    "................",
    "...........o..o.",
    "...........oooo.",
    "...........okok.",
    "....dodododoopo.",
    "...doooooooooow.",
    "..ooooooooooww..",
    ".ddddddddddww...",
  ],
  // Stretch ("play bow"): rear up, tail high, head down between front paws stretched forward.
  stretch: [
    "d...............",
    ".d..............",
    "..dodod.........",
    "..ooooooodo.....",
    "..ooooooooo.o..o",
    "..oo....oooooooo",
    "..oo......oookok",
    "..oo.......woopo",
    "..ww......owwwww",
  ],
  // Curled-up sleep: a round ball, ears up, eyes shut (dark line), tail wrapped round the front.
  sleep: [
    "................",
    "................",
    "................",
    "................",
    "....dodododo.o.o",
    "...ooooooooooooo",
    "..ooooooooookkoo",
    "..ooooooooo.o..o",
    "..dddddddddddww.",
  ],
};
