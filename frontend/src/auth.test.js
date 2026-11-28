import { describe, expect, it } from "vitest";
import { mapSupabaseUser } from "./auth";

describe("Supabase user mapping", () => {
  it("includes restaurant metadata without trusting restaurant data in a URL", () => {
    const user = mapSupabaseUser({
      id: "supabase-user",
      email: "owner@loud.test",
      user_metadata: {
        name: "Restaurant Owner",
        restaurant_name: "Spice House",
        restaurant_slug: "spice-house"
      },
      app_metadata: {
        role: "HEAD_CHEF"
      }
    });

    expect(user.name).toBe("Restaurant Owner");
    expect(user.role).toBe("HEAD_CHEF");
    expect(user.restaurant.name).toBe("Spice House");
    expect(user.restaurant.slug).toBe("spice-house");
  });
});
