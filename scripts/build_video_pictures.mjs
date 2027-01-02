// Writes apps/workspace/public/video-pictures.json: the drawings that Video Maker puts in videos.
//
// The drawings are Microsoft's Fluent Emoji (flat), MIT licensed. The file is committed, so nobody needs to run
// this to build Aadhi. To add a picture, add its name below and run, from an empty folder:
//   npm i @iconify-json/fluent-emoji-flat && node <repo>/scripts/build_video_pictures.mjs "$PWD"
import {readFileSync, writeFileSync} from 'node:fs';
import {fileURLToPath} from 'node:url';
import {join} from 'node:path';

const people = ['artist', 'astronaut', 'construction-worker', 'cook', 'dancing', 'detective', 'doctor=health-worker', 'factory-worker', 'farmer', 'firefighter',
  'judge', 'mechanic', 'office-worker', 'pilot', 'police-officer', 'scientist', 'singer', 'student', 'superhero', 'teacher', 'technologist',
  'biking', 'running', 'walking', 'in-lotus-position', 'lifting-weights', 'swimming', 'raising-hand'];
// Pictures that look to the left. The engine mirrors them, so that everything travels to the right.
const faceLeft = new Set(`automobile auto-rickshaw taxi bus delivery-truck articulated-lorry tractor bicycle motor-scooter motorcycle ambulance racing-car
  pickup-truck sport-utility-vehicle kick-scooter locomotive high-speed-train ship sailboat speedboat motor-boat helicopter fire-engine minibus
  woman-biking man-biking woman-running man-running woman-walking man-walking woman-swimming man-swimming horse elephant dog cat cow camel tiger
  rabbit turtle fish tropical-fish dolphin whale bird duck dove honeybee snail wheelchair flying-saucer goat ewe pig deer giraffe kangaroo chicken rooster t-rex snake eagle shark parrot unicorn dragon bug mouse`.split(/\s+/));
const things = `family=houses crowd=busts-in-silhouette hugging=people-hugging baby child boy girl old-man old-woman princess prince robot alien ghost santa-claus
  smiling-face-with-sunglasses grinning-face-with-smiling-eyes star-struck thinking-face partying-face smiling-face-with-heart-eyes worried-face crying-face sleeping-face exploding-head hot-face cold-face nerd-face face-with-medical-mask
  handshake clapping-hands folded-hands thumbs-up waving-hand flexed-biceps raising-hands writing-hand eyes brain heart=red-heart anatomical-heart tooth lungs footprints
  automobile auto-rickshaw taxi bus minibus delivery-truck articulated-lorry tractor bicycle motor-scooter motorcycle ambulance fire-engine racing-car pickup-truck sport-utility-vehicle kick-scooter locomotive high-speed-train airplane helicopter rocket ship sailboat speedboat parachute flying-saucer satellite fuel-pump anchor
  house house-with-garden hut office-building factory hospital school bank hotel department-store shop=convenience-store post-office stadium castle hindu-temple mosque church classical-building building-construction bridge=bridge-at-night fountain tent ferris-wheel cityscape
  laptop desktop-computer mobile-phone telephone printer keyboard battery electric-plug light-bulb camera video-camera television radio headphone studio-microphone microscope telescope satellite-antenna joystick video-game computer-disk globe=globe-showing-asia-australia internet=globe-with-meridians wireless
  gear hammer hammer-and-wrench wrench screwdriver toolbox nut-and-bolt magnet chains link broom bucket ladder scissors thread sewing-needle yarn brick wood axe hook balance-scale
  locked unlocked key shield bell alarm=alarm-clock hourglass-not-done stopwatch calendar=spiral-calendar pushpin round-pushpin compass world-map magnifying-glass=magnifying-glass-tilted-left target=bullseye puzzle-piece check=check-mark-button warning recycling-symbol megaphone loudspeaker
  money-bag money-with-wings coin credit-card dollar-banknote receipt chart-increasing chart-decreasing bar-chart shopping-cart shopping-bags package label wrapped-gift gem-stone crown ring trophy sports-medal ticket=admission-tickets
  envelope incoming-envelope love-letter open-mailbox-with-raised-flag speech-balloon thought-balloon newspaper books open-book notebook memo pencil fountain-pen paintbrush artist-palette briefcase clipboard file-folder page-facing-up scroll graduation-cap backpack ruler=straight-ruler abacus
  pill syringe stethoscope thermometer test-tube alembic dna microbe adhesive-bandage drop-of-blood lotion-bottle soap toothbrush bathtub
  sun crescent-moon full-moon star glowing-star shooting-star sparkles cloud cloud-with-rain rainbow high-voltage snowflake snowman fire droplet water-wave tornado umbrella=umbrella-with-rain-drops wind-face ringed-planet comet
  deciduous-tree evergreen-tree palm-tree cactus seedling potted-plant herb leaf=leafy-green maple-leaf fallen-leaf four-leaf-clover sheaf-of-rice sunflower rose tulip hibiscus cherry-blossom lotus bouquet mountain snow-capped-mountain volcano desert-island beach-with-umbrella rock
  dog cat cow horse goat ewe pig elephant tiger lion monkey bear panda koala rabbit mouse fox wolf camel=two-hump-camel deer giraffe kangaroo turtle snake crocodile frog chicken rooster hatching-chick duck bird dove owl parrot peacock eagle penguin fish tropical-fish dolphin whale shark octopus crab butterfly honeybee bug lady-beetle snail dragon t-rex unicorn paw-prints
  red-apple banana mango grapes watermelon pineapple strawberry lemon tangerine coconut tomato potato carrot ear-of-corn hot-pepper onion garlic eggplant broccoli mushroom peanuts bread croissant baguette-bread flatbread cheese-wedge egg cooked-rice curry-rice pot-of-food shallow-pan-of-food steaming-bowl green-salad pizza hamburger french-fries sandwich taco spaghetti sushi dumpling popcorn ice-cream soft-ice-cream doughnut cookie birthday-cake cupcake pie chocolate-bar candy honey-pot glass-of-milk hot-beverage teapot bubble-tea cup-with-straw tropical-drink clinking-glasses fork-and-knife-with-plate cooking salt canned-food takeout-box jar
  t-shirt jeans dress sari kimono scarf coat running-shoe high-heeled-shoe hiking-boot handbag glasses sunglasses top-hat billed-cap necktie lipstick nail-polish watch
  soccer-ball basketball cricket=cricket-game tennis badminton ping-pong boxing-glove skateboard kite game-die chess-pawn teddy-bear yo-yo dumbbell=person-lifting-weights fishing-pole
  musical-note musical-notes guitar drum violin saxophone musical-keyboard performing-arts clapper-board film-projector framed-picture magic-wand crystal-ball party-popper confetti-ball fireworks firecracker balloon diya-lamp red-paper-lantern candle christmas-tree jack-o-lantern
  bed couch-and-lamp chair door window mirror shower toilet bookmark baby-bottle knot basket wheelchair=manual-wheelchair luggage seat chequered-flag triangular-flag red-question-mark red-exclamation-mark hundred-points`;

const set = JSON.parse(readFileSync(join(process.argv[2] || '.', 'node_modules/@iconify-json/fluent-emoji-flat/icons.json')));
const body = id => {
  const icon = set.icons[id] || set.icons[set.aliases?.[id]?.parent];
  if (!icon) { missing.push(id); return ''; }
  return icon.body.replace(/(\d+\.\d{2})\d+/g, '$1');
};
const pictures = {}, missing = [];
const add = (name, id) => { pictures[name] = faceLeft.has(name) ? {body: body(id), flip: true} : {body: body(id)}; };
for (const item of people) {
  const [name, id = name] = item.split('=');
  for (const who of ['woman', 'man']) add(`${who}-${name}`, `${who}-${id}-medium`);
}
for (const item of things.trim().split(/\s+/)) {
  const [name, id = name] = item.split('=');
  add(name, set.icons[id + '-medium'] ? id + '-medium' : id);
}
if (missing.length) throw new Error('No picture called ' + missing.join(', '));
const out = fileURLToPath(new URL('../apps/workspace/public/video-pictures.json', import.meta.url));
writeFileSync(out, JSON.stringify({license: 'Fluent Emoji, Copyright (c) Microsoft Corporation, MIT License, https://github.com/microsoft/fluentui-emoji', size: 32, pictures}));
console.log(Object.keys(pictures).length + ' pictures');
