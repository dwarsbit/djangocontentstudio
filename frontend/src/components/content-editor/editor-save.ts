import { createContext } from "react";

/**
 * What a field can know of the editor it is in: focus mode saves the
 * page from its own top bar and names where the field is.
 */
export interface EditorSave {
  // Saves like a click on Save; null where the editor cannot save
  // (read-only, or a save is running).
  save: (() => void) | null;
  // The form has unsaved changes.
  dirty: boolean;
  // Where the form is: the model's name, then the object's.
  trail: string[];
}

export const EditorSaveContext = createContext<EditorSave | null>(null);
