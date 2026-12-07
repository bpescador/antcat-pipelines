# frozen_string_literal: true
#
# references_pdf_status_export.rb -- every AntCat reference with what AntCat holds for it: a PDF file, only a
# link, or nothing; and how much the catalogue uses it. READ ONLY (plucks and counts; nothing is saved, and the
# reference text is read from its cache column or formatted in memory, never written back).
#
# Why (Brian, 7 Dec 2026): a list of the PDFs AntCat still needs, with the citation, the full reference and
# the link, so he can look for them; the most used references first.
#
# Run with run_readonly_export.sh; writes "$OUT_PREFIX"_references_pdf_status.tsv:
#   reference_id, key, year, type, nesting_reference_id, pdf (file | link | none), file_name, url,
#   described_names (protonyms whose authorship cites it), history_items, full_reference

out = "#{ENV.fetch('OUT_PREFIX')}_references_pdf_status.tsv"
clean = ->(v) { v.to_s.tr("\t\r\n", '   ').squeeze(' ').strip }

docs = {}
ReferenceDocument.pluck(:reference_id, :file_file_name, :url).each { |rid, f, u| docs[rid] = [f, u] }
described = Citation.group(:reference_id).count
history = HistoryItem.where.not(reference_id: nil).group(:reference_id).count

rows = 0
File.open(out, 'w') do |f|
  f.puts %w[reference_id key year type nesting_reference_id pdf file_name url described_names history_items full_reference].join("\t")
  Reference.find_each do |r|
    file, url = docs[r.id]
    pdf = file.present? ? 'file' : (url.present? ? 'link' : 'none')
    full = r.plain_text_cache.presence || References::Formatted::PlainText.new(r).call
    f.puts [r.id, r.key.plain_text_key_with_suffixed_year, r.year, r.type, r.nesting_reference_id, pdf, file, url,
            described[r.id].to_i, history[r.id].to_i, full].map(&clean).join("\t")
    rows += 1
  end
end
puts "#{rows} references -> #{out}"
puts "pdf: #{docs.count { |_, (f, _)| f.present? }} with a file, #{docs.count { |_, (f, u)| f.blank? && u.present? }} link only"
