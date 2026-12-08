import { apiRequest } from "@/lib/api-client";
import type { Farm } from "@/lib/demo-data";

type FarmConfig = {
  name: string;
  area_m2: number;
  weather: Farm["weather"];
  soil: { type: Farm["soil"]; initial_moisture_percent: number };
  simulation: { speed_multiplier: number; random_seed: number };
};

type FarmResponse = FarmConfig & { id: string };
type FarmPage = { items: FarmResponse[]; total: number };

function toFarm(row: FarmResponse): Farm {
  return {
    id: row.id,
    name: row.name,
    location: "",
    area: row.area_m2,
    soil: row.soil.type,
    moisture: row.soil.initial_moisture_percent,
    weather: row.weather,
    speed: row.simulation.speed_multiplier,
    seed: row.simulation.random_seed,
    status: "ready",
    worker: null,
  };
}

export async function loadFarms(signal: AbortSignal): Promise<Farm[]> {
  const items: FarmResponse[] = [];
  while (true) {
    const page = await apiRequest<FarmPage>(
      `/api/farms?limit=100&offset=${items.length}`,
      { signal },
    );
    items.push(...page.items);
    if (!page.items.length || items.length >= page.total)
      return items.map(toFarm);
  }
}

export async function persistFarm(farm: Farm, existing?: Farm): Promise<Farm> {
  const config: FarmConfig = {
    name: farm.name,
    area_m2: farm.area,
    weather: farm.weather,
    soil: { type: farm.soil, initial_moisture_percent: farm.moisture },
    simulation: { speed_multiplier: farm.speed, random_seed: farm.seed },
  };
  // Omit unchanged values, including seeds too large for a JavaScript integer.
  const payload = existing
    ? {
        name: farm.name !== existing.name ? config.name : undefined,
        area_m2: farm.area !== existing.area ? config.area_m2 : undefined,
        weather: farm.weather !== existing.weather ? config.weather : undefined,
        soil:
          farm.soil !== existing.soil || farm.moisture !== existing.moisture
            ? {
                type:
                  farm.soil !== existing.soil ? config.soil.type : undefined,
                initial_moisture_percent:
                  farm.moisture !== existing.moisture
                    ? config.soil.initial_moisture_percent
                    : undefined,
              }
            : undefined,
        simulation:
          farm.speed !== existing.speed || farm.seed !== existing.seed
            ? {
                speed_multiplier:
                  farm.speed !== existing.speed
                    ? config.simulation.speed_multiplier
                    : undefined,
                random_seed:
                  farm.seed !== existing.seed
                    ? config.simulation.random_seed
                    : undefined,
              }
            : undefined,
      }
    : config;
  const row = await apiRequest<FarmResponse>(
    existing ? `/api/farms/${encodeURIComponent(existing.id)}` : "/api/farms",
    { method: existing ? "PATCH" : "POST", body: JSON.stringify(payload) },
  );
  return toFarm(row);
}
