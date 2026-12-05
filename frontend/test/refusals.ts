import { ApiError } from "@/lib/api/errors";

// The server's refusals that the tests of several screens name with `api.refuse`, as the backend words them.

/**
 * The refusal of a wrong code from the authenticator or a wrong recovery code: 401 at sign-in, 400 inside a session,
 * where 401 would end it.
 */
export const wrongCode = ({ atSignIn = false } = {}) =>
  new ApiError("That code is not correct.", atSignIn ? 401 : 400, undefined, { code: "wrong_code" });

/** The refusal of a password by the requirement of the password rule that failed. */
export const passwordRefused = (requirement: string, sentence: string) =>
  new ApiError(sentence, 422, undefined, { code: "password_refused", requirement });

/** The refusal of what a hub's members may do, to a user who is not one. */
export const hubAccessRequired = () => new ApiError("Hub access required", 403);
