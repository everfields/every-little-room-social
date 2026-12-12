# room: every video is one little room

**Approved by Carlos on 2026-12-12** on one sample (Room 1, Doozie), every-little-room D-167: "me parece que la dirección esta ... es la buena ... identificar los productos, las novedades, las cosas nuevas y linkarlos a nuestra marca". It replaces `answer` on this account.

The same house at night, in our own art. Each video is one numbered room: a door opens, a name is said, the real toy stands on the table at its true size, one curious thing is told, the light takes the room and the house says its name and address. The house fills up: rooms already told stay lit. The device never changes; only the subject does.

- **Audience:** the grown-up who hears the names and pays: parents, grandparents, aunts and uncles of preschoolers. Never a child. Every first line speaks to that adult.
- **Promise:** your kid's world, explained in about 20 seconds.
- **Tone:** warm, adult to adult, dry. One friend who happens to know. No cartoon voice, no exclamation marks, no selling, no "link in bio", no price unless it is the story.
- **What it is about:** the story first (who this is, why the adult should care), one curious thing, one dry line. Sizes and dates only when they are the curious thing.

## The four beats (20 to 22 seconds, about 48 spoken words before the closing)
| Beat | Line | On screen |
|---|---|---|
| a | `hook`: one line to the adult · `name`: the name they are about to hear | the house, the door of this room opens, the name in large type |
| b | `who`: who it is and why they care · `size`: the toy at its real size | the maker's photo on the table, against a sheet of printer paper at the same scale |
| c | `fact`: the one curious thing · `punch`: the dry line | a pinned calendar, checklist or note; then a gift tag, sometimes with a word struck out |
| d | "Your kid's world, one room at a time." · "Every Little Room dot com." | the house, this room lit, the name and **everylittleroom.com** |

The closing is the same in every room, word for word (Carlos, 2026-12-12: "para la siguiente, que aparezca el .com").

## The six angles
Who is...? · How big, really? · What's in the box (and what isn't) · What does not exist yet · What goes with what she has · Grown-up decoder.

## The photo (every-little-room D-166)
The line in `answer`'s brief that bans product photos **does not apply here**. These rules do:
1. Only the **maker's own** product photo, from its product page, newsroom or press kit. Never Amazon's images, never a store's server (Walmart, Target), never an agency, a reviewer or a marketplace seller. `photo.py` refuses any address that is not on its list of makers.
2. The product stays **real pixels**: cut out of its white background, scaled and placed. Never redrawn, recoloured, completed or animated, by hand or by AI. The characters appear only there.
3. Credit on screen, "Photo: <maker>", beside the toy and in the end card, and in the description. The address, page and sha256 are in the batch and in the post's record; the file itself is fetched at render time and never committed.
4. The affiliate and independence lines are in the video and in the description.
5. A complaint: the video comes down the same day. A strike pauses this route on the channel.

## Facts
Every `who`, `size` and `fact` line names its sources in the piece: the page of ours it opens, the maker's page, the show's official site. "The only one we've found" is said that way, never "the only one". What a source doesn't say is not said. A room that expires carries `latest`; a room that waits for a product to be on sale carries `hold`.

## Never
The show's cat-shaped house, logo, music or footage; a drawn character; anything addressed to a child; invented people, reviews or testing; fake urgency; "#N" or "1/2" in a title or caption (the intake reads a serial).

## YouTube settings
- **Not made for kids**: the adapter always sends `selfDeclaredMadeForKids: false`. The audience is the adult buyer.
- **Altered or synthetic content: not declared.** YouTube asks for the label when realistic content is AI-made or altered in a way a viewer could take for a real person, place or event (support.google.com/youtube/answer/14328491, read 2026-12-12). Here the pictures are drawn, the photo is real and unaltered, and the narrator is a stock voice that imitates nobody. "Synthetic voice" is still said in the end card and in the description. If YouTube's rule starts naming narration, set `synthetic_media: true` on the network in `social.json`.
- Title: what an adult would type ("Who is Doozie?", "How big is Gabby's Dollhouse, really?").

## Sound
A stock synthetic voice (Kokoro-82M, `af_heart`, Apache-2.0) and a music-box motif, a door and small props written as code (`sound.py`): nothing to license. Loudness near -14 LUFS.

## Same house, not the same picture
Four skies, the street on either side, the doors' order, the toy, its wall colour and its fact device change the picture from room to room. Measured on the first five (the intake's perceptual hash): 9.0 to 16.0 bits apart, 28 from every older video. A second render of one room sits at 0 to 2. The house and the closing are meant to repeat, so `social.json` sets `intake.phash_distance` to 6 (the default is 10): it still stops a re-render or a re-captioned copy, and lets two different rooms of one house through. The caption and title checks are unchanged.

## How a room is made
`everfields/every-little-room`: `node scripts/rooms/rooms.mjs` gathers the facts, builds the batch from the written words and draws the stills; the PC renders and queues. A person or the weekly `cos-social` run writes only the angle, six lines, the curious thing and the tag. `template.json` holds everything fixed; `make.py`, `scene/`, `photo.py` and `sound.py` are the machine. About one minute of rendering per room on this PC's CPU, no GPU, no model.

The house is in its winter dress (snow, garland). It needs a plain one for the rest of the year: `template.json` `house.season`.
