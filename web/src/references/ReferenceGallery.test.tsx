import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { expect, test, vi } from "vitest";

import type { Reference } from "../api/types";
import { REFERENCES } from "../test/fixtures";
import { ReferenceGallery } from "./ReferenceGallery";

/** The fixture reference at `index`; the fixture holds seven, so a miss is a broken fixture. */
function referenceAt(index: number): Reference {
  const reference = REFERENCES[index];
  if (reference === undefined) throw new Error(`The references fixture has no entry ${index}.`);
  return reference;
}

const FIRST = referenceAt(0);
const SECOND = referenceAt(1);

function renderGallery(references = REFERENCES) {
  const onPick = vi.fn();
  const onStartBlank = vi.fn();
  const user = userEvent.setup();
  render(<ReferenceGallery references={references} onPick={onPick} onStartBlank={onStartBlank} />);
  return { onPick, onStartBlank, user };
}

test("a reference card can be picked from the keyboard", async () => {
  // Arrange
  const { onPick, user } = renderGallery();

  // Act
  await user.tab();
  await user.keyboard("{Enter}");

  // Assert
  expect(onPick).toHaveBeenCalledWith(FIRST);
});

test("the gallery is a labelled list with one named card per reference plus Start from defaults", () => {
  renderGallery();

  const list = screen.getByRole("list", { name: "Reference designs" });
  expect(within(list).getAllByRole("listitem")).toHaveLength(REFERENCES.length + 1);
  for (const reference of REFERENCES) {
    expect(within(list).getByRole("button", { name: reference.name })).toBeInTheDocument();
  }
});

test("each card shows its render from the API URL and no numbers beyond its name", () => {
  renderGallery();

  const card = screen.getByRole("button", { name: FIRST.name });
  const image = card.querySelector("img");
  expect(image).not.toBeNull();
  expect(image?.getAttribute("src")).toBe(FIRST.image_url);
  expect(image?.getAttribute("alt")).toBe("");
  expect(image?.getAttribute("loading")).toBe("lazy");
  expect(card.textContent).toBe(FIRST.name);
});

test("a reference without an image shows a placeholder, not a broken image", () => {
  const noImage = { ...SECOND, image_url: null };
  renderGallery([FIRST, noImage]);

  const card = screen.getByRole("button", { name: noImage.name });
  expect(card.querySelector("img")).toBeNull();
  expect(card.querySelector("[aria-hidden='true']")).not.toBeNull();
});

test("Start from defaults calls onStartBlank", async () => {
  const { onPick, onStartBlank, user } = renderGallery();

  await user.click(screen.getByRole("button", { name: "Start from defaults" }));

  expect(onStartBlank).toHaveBeenCalledTimes(1);
  expect(onPick).not.toHaveBeenCalled();
});

test("a hostile reference name renders literally", () => {
  const hostile = { ...FIRST, name: "<img src=x onerror=alert(1)>", image_url: null };
  renderGallery([hostile]);

  expect(screen.getByRole("button", { name: hostile.name })).toBeInTheDocument();
  expect(document.querySelector("img")).toBeNull();
});
