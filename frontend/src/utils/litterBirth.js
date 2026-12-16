export function litterBirthDraft(cageId, date, count = null) {
  return {cage_id:cageId, birth_date:date, count, parents:'', generation:'', notes:'',
    loading:false, parentsEdited:false, generationEdited:false}
}

export function litterBirthPayload({cage_id, birth_date, count, parents, generation, notes, expected_pair}) {
  return {cage_id, birth_date, count:count ?? null, parents, generation, notes, expected_pair:expected_pair ?? null}
}
