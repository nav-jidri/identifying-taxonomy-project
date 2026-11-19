export type Method = 'Our model' | 'CNN only' | 'MMseqs2' | 'BLAST'

export interface Dataset {
  id: string
  name: string
  location: string
  description: string
  is_simulated: boolean
  citation: string | null
  n_samples: number
  n_asvs: number
}

export interface Summary {
  reference_species: number
  methods: Method[]
}

export interface UploadResponse {
  id: string
}

export interface JobStatus {
  state: 'queued' | 'running' | 'done' | 'error'
  step: string | null
  progress: number
  message: string | null
}

export interface SamplePoint {
  sample_id: string
  site: string | null
  lat: number | null
  lon: number | null
  date: string | null
  reads: number
}

export interface Overview {
  dataset: Dataset
  counts: {
    species: number
    genus_or_family: number
    unknown_groups: number
    samples: number
  }
  samples: SamplePoint[]
  top_species: { name: string; common_name: string | null; reads: number }[]
  agreement: { compared_with: string; shared_species_calls: number; agree: number } | null
}

export interface SpeciesCard {
  name: string
  common_name: string | null
  family: string | null
  image_url: string | null
  n_samples: number
  reads: number
  confidence: number
  verified: boolean
}

export interface SpeciesInfo {
  name: string
  accepted_name: string | null
  also_known_as: string | null
  rank: 'species' | 'genus' | 'family'
  common_names: string[]
  class: string | null
  order: string | null
  family: string | null
  habitat: { marine: boolean | null; brackish: boolean | null; freshwater: boolean | null }
  description: string | null
  description_source: string | null
  image_url: string | null
  image_credit_url: string | null
  top_countries: { country: string; records: number }[]
  occurrence_count: number | null
  iucn: string | null
  links: { gbif: string | null; worms: string | null; wikipedia: string | null; fishbase: string | null }
  data_source: 'live' | 'cache' | 'unavailable'
  cached_at: string | null
}

export interface SpeciesDetail {
  info: SpeciesInfo
  in_dataset: {
    total_reads: number
    confidence: number
    verified: boolean
    samples: { sample_id: string; lat: number | null; lon: number | null; reads: number }[]
    other_methods: {
      method: Method
      call: string | null
      rank: string
      identity: number | null
      agrees: boolean
    }[]
  }
}

export interface UnknownGroup {
  group_id: string
  label: string
  rank: 'genus' | 'family' | 'unresolved'
  taxon: string | null
  family: string | null
  info: SpeciesInfo | null
  confidence: number
  best_identity: number | null
  possibly_novel: boolean
  n_asvs: number
  reads: number
  samples: string[]
}

export interface Unknowns {
  groups: UnknownGroup[]
  points: { x: number; y: number; group_id: string }[]
}

export interface DiversityValues {
  richness: number
  shannon: number
  simpson: number
}

export interface Biodiversity {
  has_truth: boolean
  samples: {
    sample_id: string
    lat: number | null
    lon: number | null
    values: {
      our_model: DiversityValues
      probabilistic: DiversityValues
      mmseqs2: DiversityValues
      blast: DiversityValues
    }
    truth: DiversityValues | null
  }[]
}

export interface Performance {
  comparison: {
    method: Method
    species: number
    genus: number
    family: number
    unknown_named_as_known: number
  }[]
  completeness: { completeness: number; method: Method; species: number; genus: number }[]
  diversity_error: { completeness: number; estimate: string; shannon_error: number }[]
  limitations: string[]
}

export interface ReportSummary {
  dataset: Dataset
  counts: {
    species: number
    genus_or_family: number
    unknown_groups: number
    samples: number
  }
  top_species: { name: string; common_name: string | null; n_samples: number; reads: number }[]
  unknown_groups: { label: string; n_asvs: number; reads: number }[]
  diversity: {
    sample_id: string
    our_model: DiversityValues
    probabilistic: DiversityValues
  }[]
}
