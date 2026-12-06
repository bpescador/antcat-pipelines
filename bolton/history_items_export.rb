# history_items_export.rb -- READ ONLY. AntCat's history for the NGC comparison, as stored (not as rendered).
#
# Why: the July 2026 NGC comparisons read AntCat's history from the rendered worldants text. Since November 2026
# about 97% of the history is structured (a type, the other name, a reference and pages per item), so the comparison
# can match on ids instead of parsing prose. This runner only SELECTs (pluck); it saves nothing.
#
# Run from the Mac, one command:
#   bash run_readonly_export.sh history_items_export.rb ngchist_YYYYMMDD OUTDIR
# Files ("$OUT_PREFIX"_ + ...), tab-separated with a header row; tabs and line breaks inside a value become spaces:
#   history_items.tsv  every history item, in page order (protonym, position)
#   protonyms.tsv      every protonym: name, rank type, original citation, flags
#   taxa.tsv           every taxon: name, rank, status, protonym, current taxon
#   references.tsv     every reference: key with suffixed year, authors, year, Bolton key, nesting reference
require 'digest'

prefix = ENV.fetch('OUT_PREFIX')

def clean(v)
  v.nil? ? '' : v.to_s.gsub(/[\t\r\n]+/, ' ')
end

def dump(path, header, rows)
  n = 0
  File.open(path, 'w') do |f|
    f.puts header.join("\t")
    rows.each { |r| f.puts r.map { |v| clean(v) }.join("\t"); n += 1 }
  end
  puts "#{File.basename(path)}: #{n} rows, md5 #{Digest::MD5.file(path).hexdigest}"
end

h = %w[id protonym_id position rank type subtype picked_value text_value reference_id pages object_protonym_id
       object_taxon_id force_author_citation citation_note taxt]
dump "#{prefix}_history_items.tsv", h,
  HistoryItem.order(:protonym_id, :position).pluck(*h.map(&:to_sym))

dump "#{prefix}_protonyms.tsv",
  %w[id name name_type fossil sic nomen_nudum ichnotaxon reference_id pages forms],
  Protonym.joins(:name).joins(:authorship).order(:id).pluck(
    'protonyms.id', 'names.name', 'names.type', 'protonyms.fossil', 'protonyms.sic', 'protonyms.nomen_nudum',
    'protonyms.ichnotaxon', 'citations.reference_id', 'citations.pages', 'protonyms.forms'
  )

dump "#{prefix}_taxa.tsv",
  %w[id name type status protonym_id current_taxon_id homonym_replaced_by_id original_combination unresolved_homonym],
  Taxon.order(:id).pluck(
    :id, :name_cache, :type, :status, :protonym_id, :current_taxon_id, :homonym_replaced_by_id,
    :original_combination, :unresolved_homonym
  )

dump "#{prefix}_references.tsv",
  %w[id key year year_suffix stated_year online_early authors type nesting_reference_id bolton_key pagination],
  Reference.order(:id).pluck(
    :id, :key_with_suffixed_year_cache, :year, :year_suffix, :stated_year, :online_early,
    :author_names_string_cache, :type, :nesting_reference_id, :bolton_key, :pagination
  )

puts "history items by type:"
HistoryItem.group(:type).count.sort_by { |_, c| -c }.each { |t, c| puts format('  %7d  %s', c, t) }
