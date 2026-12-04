# GAP and the Atlas character table for M23. Inversion acts on conjugacy classes.
t := CharacterTable("M23");;
labels := ClassNames(t);;
inv := PowerMap(t, -1);;
route := ["2a", "4a", "23a"];;
images := List(route, x -> labels[inv[Position(labels, x)]]);;
Print("Route classes: ", route, "\nUnder inversion: ", images, "\n");
if Set(images) = Set(route) or images[3] <> "23b" then
    Error("Unexpected inversion action for the displayed M23 route");
fi;
Print("M23 obstruction verified: the class multiset is not rational.\n");
QUIT;
