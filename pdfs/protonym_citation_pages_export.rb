# frozen_string_literal: true
#
# protonym_citation_pages_export.rb -- every protonym with the page its authorship cites and the pagination of the
# reference it cites, so pages that fall outside their reference can be found. READ ONLY (reads only).
#
# Why (Brian, 19 Dec 2026): on 19 Dec twenty protonyms turned out to cite the wrong reference, usually one letter
# off among same-year papers of one author (Cole 1953a for 1953b, Brown 1950b for 1950d). A cited page outside
# the reference's own pages finds such cases in bulk; each is then settled from the PDFs.
#
# Run with gender/run_readonly_export.sh; writes "$OUT_PREFIX"_protonym_citation_pages.tsv:
#   protonym_id, name, name_type, authorship_reference_id, pages, reference_key, reference_type, pagination,
#   nesting_reference_id, nesting_pagination, full_reference

ActiveRecord::Base.logger = nil
out = "#{ENV.fetch('OUT_PREFIX')}_protonym_citation_pages.tsv"
clean = ->(v) { v.to_s.tr("\t\r\n", '   ').squeeze(' ').strip }

refs = {}
Reference.find_each do |r|
  refs[r.id] = [r.key.plain_text_key_with_suffixed_year, r.type, r.pagination, r.nesting_reference_id,
                r.plain_text_cache.presence || References::Formatted::PlainText.new(r).call]
end

rows = 0
File.open(out, 'w') do |f|
  f.puts %w[protonym_id name name_type authorship_reference_id pages reference_key reference_type pagination
            nesting_reference_id nesting_pagination full_reference].join("\t")
  Protonym.preload(:name, :authorship).find_each do |p|
    rid = p.authorship&.reference_id
    key, type, pagination, nest, full = refs[rid] || []
    f.puts [p.id, p.name&.name, p.name&.type, rid, p.authorship&.pages, key, type, pagination, nest,
            (refs[nest] || [])[2], full].map(&clean).join("\t")
    rows += 1
  end
end
puts "protonyms: #{rows}"
puts "Wrote #{out}"
