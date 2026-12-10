import { test } from "node:test";
import assert from "node:assert/strict";
import { authorLines, firstFamily, guessedNames, reversedName, surname, type AuthorLike } from "../src/lib/authors.ts";

const a = (over: Partial<AuthorLike>): AuthorLike => ({ family: "", particle: "", given: "", suffix: "", literal: "", guess: false, ...over });

test("a name is written with its particle in front of the family name", () => {
  const n = a({ family: "Bovenkamp", particle: "van den", given: "M" });
  assert.equal(surname(n), "van den Bovenkamp");
  assert.equal(reversedName(n), "van den Bovenkamp, M");
  assert.equal(reversedName(a({ family: "Smith", given: "John", suffix: "Jr" })), "Smith, John, Jr");
  assert.equal(reversedName(a({ literal: "The ATLAS Collaboration" })), "The ATLAS Collaboration");
});

test("the editing box has one author per line", () => {
  assert.equal(authorLines([a({ family: "Smith", given: "J" }), a({ family: "Wolf", particle: "de", given: "C" })]), "Smith, J\nde Wolf, C");
  assert.equal(authorLines([]), "");
});

test("guessed names are listed as they read, and the first family name is lower case", () => {
  const list = [a({ family: "Smith", given: "John", guess: true }), a({ family: "Lee", given: "K" })];
  assert.deepEqual(guessedNames(list), ["John Smith"]);
  assert.equal(firstFamily(list), "smith");
  assert.equal(firstFamily([]), "");
});
